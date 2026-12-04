"""Accel window study: which short-vs-long RS difference best predicts the next
1-2 weeks' relative return?  Point-in-time, per-region percentiles exactly as
engine_rotation ranks them (all names in the region), evaluated on the liquid
subset, entry at next open, exit at close t+h.

Writes per-(region, date, variant, h) rows to rows.parquet + progress to log.
"""
import sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd, pyarrow.dataset as ds

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[3]          # sp500-dashboard/
OUT = Path(sys.argv[1])
W = {"1w": 5, "2w": 10, "1m": 21, "2m": 42, "3m": 63, "6m": 126}
SHORT = ["1w", "2w", "1m"]
LONG = ["1m", "2m", "3m", "6m"]
HS = [5, 10]
STEP = 5

uni = pd.read_csv(ROOT / "data/universe.csv", dtype={"symbol": str})
uni = uni[uni.sector.notna() & (uni.sector != "ETF")]
cnt = uni.region.value_counts()
regions = [r for r in cnt.index if cnt[r] >= 100 and r != "Europe"]
dset = ds.dataset(ROOT / "data/ohlcv.parquet")


def log(msg):
    with open(OUT / "log.txt", "a") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def pct(a):
    return pd.DataFrame(a).rank(axis=1, pct=True).values * 100.0


def row_ic(s, f, m, nmin):
    s = np.where(m, s, np.nan); f = np.where(m, f, np.nan)
    rs = pd.DataFrame(s).rank(axis=1).values
    rf = pd.DataFrame(f).rank(axis=1).values
    rs = rs - np.nanmean(rs, 1, keepdims=True)
    rf = rf - np.nanmean(rf, 1, keepdims=True)
    num = np.nansum(rs * rf, 1)
    den = np.sqrt(np.nansum(rs ** 2, 1) * np.nansum(rf ** 2, 1))
    n = m.sum(1)
    return np.where((n >= nmin) & (den > 0), num / np.where(den > 0, den, 1), np.nan)


def winsor(f, m):
    f = np.where(m, f, np.nan)
    lo = np.nanpercentile(f, 1, axis=1, keepdims=True)
    hi = np.nanpercentile(f, 99, axis=1, keepdims=True)
    return np.clip(f, lo, hi)


def quint(s, fw, m):
    s = np.where(m, s, np.nan)
    p = pd.DataFrame(s).rank(axis=1, pct=True).values
    top = np.nanmean(np.where(p > 0.8, fw, np.nan), 1)
    bot = np.nanmean(np.where(p <= 0.2, fw, np.nan), 1)
    mid = np.nanmean(np.where(np.isfinite(p), fw, np.nan), 1)
    return top - bot, top - mid


def run_region(reg):
    syms = uni.loc[uni.region == reg, "symbol"].tolist()
    t = dset.to_table(columns=["symbol", "date", "open", "close", "volume"],
                      filter=ds.field("symbol").isin(syms)).to_pandas()
    t = t[t.date >= "2014-06-01"].drop_duplicates(["date", "symbol"], keep="last")
    C = t.pivot(index="date", columns="symbol", values="close").sort_index()
    O = t.pivot(index="date", columns="symbol", values="open").reindex(C.index)
    V = t.pivot(index="date", columns="symbol", values="volume").reindex(C.index)
    del t
    # region calendar: drop stray dates where only a handful of names printed
    n = C.notna().sum(1)
    ref = n.rolling(41, center=True, min_periods=1).max()
    keep = n >= 0.5 * ref
    C, O, V = C[keep], O[keep], V[keep]
    live = C.notna().values                      # printed a bar that day
    Cf = C.ffill(limit=3).values
    Ov = O.values
    val20 = (C * V).rolling(20, min_periods=15).mean().values
    dates = C.index
    N = len(dates)
    T = np.arange(130, N - max(HS) - 1, STEP)
    T = T[dates[T] >= pd.Timestamp("2016-07-01")]
    if len(T) < 20:
        return None

    def ret(n, lag=0):
        a, b = Cf[T - lag], Cf[T - n]
        with np.errstate(all="ignore"):
            r = a / b - 1.0
        r[~np.isfinite(r) | (b <= 0)] = np.nan
        return r

    R = {k: ret(v) for k, v in W.items()}
    elig = live[T] & np.isfinite(R["6m"])            # engine needs a 6M return
    for k in R:
        R[k] = np.where(elig, R[k], np.nan)
    P = {k: pct(R[k]) for k in R}
    blend = 0.3 * R["1m"] + 0.4 * R["3m"] + 0.3 * R["6m"]
    mom = pct(blend)

    # sector medians (raw TV sector within the region), >=5 live names
    secs = uni.set_index("symbol").reindex(C.columns)["sector"].fillna("?").values
    SM = {}
    for k in ("1w", "2w", "1m", "2m", "3m", "6m"):
        out = np.full_like(R[k], np.nan)
        for sc in np.unique(secs):
            cols = np.flatnonzero(secs == sc)
            blk = R[k][:, cols]
            ok = np.isfinite(blk).sum(1) >= 5
            med = np.nanmedian(blk, 1)
            med[~ok] = np.nan
            out[:, cols] = np.where(np.isfinite(blk), med[:, None], np.nan)
        SM[k] = out
    PS = {k: pct(SM[k]) for k in SM}
    PR = {k: pct(R[k] - SM[k]) for k in SM}
    sig = {"OV_1m_6m": P["1m"] - P["6m"], "OV_2w_1m": P["2w"] - P["1m"],
           "OV_2w_2m": P["2w"] - P["2m"], "LV_1w": P["1w"], "LV_1m": P["1m"],
           "mom_score": mom}
    for k in ("1w", "2w", "1m", "3m", "6m"):
        sig[f"SL_{k}"] = PS[k]
    for k in ("1w", "2w", "1m"):
        sig[f"RIN_{k}"] = PR[k]
    for s_, l_ in (("1w", "1m"), ("2w", "1m"), ("2w", "2m"), ("2w", "3m"), ("1m", "3m"),
                   ("1m", "6m"), ("2w", "6m")):
        sig[f"SA_{s_}_{l_}"] = PS[s_] - PS[l_]
        sig[f"RA_{s_}_{l_}"] = PR[s_] - PR[l_]
    sig["SL1m_x_RIN1w"] = PS["1m"] - PR["1w"]     # strong sector, name dipped vs sector

    # liquidity subsets (point-in-time)
    v20 = val20[T]
    vr = pd.DataFrame(np.where(elig, v20, np.nan)).rank(axis=1, pct=True).values
    subsets = {"liq40": elig & (vr >= 0.6)}
    if reg == "US":
        subsets["us10m"] = elig & (v20 >= 10e6)
        subsets["us50m"] = elig & (v20 >= 50e6)

    rows = []
    for h in HS:
        ent = Ov[T + 1]
        ext = Cf[T + h]
        with np.errstate(all="ignore"):
            F = ext / ent - 1.0
        F[~np.isfinite(F) | (ent <= 0)] = np.nan
        for sub, m0 in subsets.items():
            m = m0 & np.isfinite(F)
            fw = winsor(F, m)
            lead = m & (mom >= 70)
            nlead = lead.sum(1)
            for name, S in sig.items():
                mm = m & np.isfinite(S)
                ic = row_ic(S, F, mm, 30)
                qs, tx = quint(S, fw, mm)
                ml = lead & np.isfinite(S)
                lic = row_ic(S, F, ml, 20)
                pos = np.nanmean(np.where(ml & (S > 0), fw, np.nan), 1)
                neg = np.nanmean(np.where(ml & (S <= 0), fw, np.nan), 1)
                lsp = np.where((ml & (S > 0)).sum(1) >= 5, pos - neg, np.nan)
                lsp = np.where((ml & (S <= 0)).sum(1) >= 5, lsp, np.nan)
                # stability: rank corr of this signal with itself one step later
                if h == HS[0] and sub in ("liq40",):
                    ac = np.full(len(T), np.nan)
                    ac[:-1] = row_ic(S[:-1], S[1:], mm[:-1] & np.isfinite(S[1:]), 30)
                else:
                    ac = np.full(len(T), np.nan)
                # corr with the CURRENT accel definition
                cur = row_ic(S, sig["OV_1m_6m"], mm & np.isfinite(sig["OV_1m_6m"]), 30)
                for i in range(len(T)):
                    rows.append((reg, sub, h, name, dates[T[i]], ic[i], qs[i] * 100,
                                 tx[i] * 100, lic[i], lsp[i] * 100, ac[i], cur[i],
                                 int(mm[i].sum()), int(nlead[i])))
    return pd.DataFrame(rows, columns=["region", "sub", "h", "sig", "date", "ic", "q5q1",
                                       "topex", "lead_ic", "lead_sp", "autoc", "corr_cur",
                                       "n", "nlead"])


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    order = ["US"] + [r for r in regions if r != "US"]
    parts = []
    for reg in order:
        t0 = time.time()
        try:
            df = run_region(reg)
        except Exception as e:                          # noqa: BLE001
            log(f"{reg} FAILED {e!r}")
            continue
        if df is None:
            log(f"{reg} skipped (short history)")
            continue
        df.to_parquet(OUT / f"rows_{reg.replace(' ', '_')}.parquet")
        log(f"{reg} done rows={len(df)} dates={df.date.nunique()} {time.time()-t0:.0f}s")
    log("ALL DONE")
