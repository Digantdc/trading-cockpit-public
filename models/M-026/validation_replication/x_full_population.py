"""EXTENDED (beyond T1-T5): replicate the fields on ALL 82,445 panel rows + row-set completeness, vectorised, independent of the sample scripts."""
import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

BIG = 100000
panel = load_panel()
spy = spy_dates()
rel = releases()[["symbol", "event_date", "reaction_date", "session"]]
rel = rel.sort_values(["symbol", "event_date"], kind="stable").drop_duplicates(["symbol", "event_date"], keep="first")
rel_known = rel[rel["session"].isin(["before_open", "during_market", "after_close"]) & rel["reaction_date"].notna()].copy()
syms = sorted(set(rel["symbol"].unique()) | set(panel["symbol"].unique()))
cmap = {s: i for i, s in enumerate(syms)}
bars = read_bars(syms, cols=("symbol", "date", "close", "volume"))
bcode = bars["symbol"].map(cmap).values.astype(np.int64)
bkey = bcode * BIG + bars["dn"].values
o = np.argsort(bkey, kind="stable"); bkey = bkey[o]; bcl = bars["close"].values[o]; bvo = bars["volume"].values[o]; bcod = bcode[o]
blk_start = np.searchsorted(bcod, np.arange(len(syms)))          # first row of each symbol's block
print("bars", len(bkey), "symbols with bars", len(np.unique(bcod)))


def look(keys):
    j = np.minimum(np.searchsorted(bkey, keys), len(bkey) - 1)
    return j, bkey[j] == keys


def measure(df):
    """df has symbol, reaction_date. returns dict of arrays (positions in bar arrays) + session index."""
    code = df["symbol"].map(cmap).values.astype(np.int64)
    R = dn(df["reaction_date"].values)
    i = np.searchsorted(spy, R)
    isess = (i < len(spy)) & (spy[np.minimum(i, len(spy) - 1)] == R) & (i > 0)
    P = np.where(isess, spy[np.maximum(i - 1, 0)], -1)
    jR, okR = look(code * BIG + R); jP, okP = look(code * BIG + np.where(isess, P, 0))
    meas = isess & okR & okP
    ret = np.where(meas, bcl[jR] / np.where(meas, bcl[jP], 1) - 1, np.nan)
    return dict(code=code, R=R, i=i, isess=isess, P=P, jR=jR, jP=jP, meas=meas, ret=ret, volR=np.where(meas, bvo[jR], np.nan), priceP=np.where(meas, bcl[jP], np.nan))


res = {}
# ------------------------------------------------------------------ A. row-set completeness
mk = measure(rel_known)
rk = rel_known.assign(meas=mk["meas"], ret=mk["ret"], volR=mk["volR"], Rn=mk["R"])
print("session-known releases:", len(rk), "| measurable (R & T-1 bars, SPY session):", int(rk["meas"].sum()))
mm = rk[rk["meas"]].sort_values(["symbol", "event_date"], kind="stable")
A_set = mm.drop_duplicates(["symbol", "Rn"], keep="first")                                   # dedupe among measurable rows
mm_ok = mm[(mm["ret"].abs() < 1.5) & (mm["volR"] > 0)]
B_set = rk.sort_values(["symbol", "event_date"], kind="stable").drop_duplicates(["symbol", "Rn"], keep="first")
B_set = B_set[B_set["meas"]]                                                                  # dedupe among all session-known rows first
pk = set(zip(panel["symbol"], panel["event_date"]))
for nm, S in (("dedupe among measurable", A_set), ("dedupe before measurability", B_set)):
    mk_ = set(zip(S["symbol"], S["event_date"]))
    print(f"row-set [{nm}]: mine {len(mk_)} | panel {len(pk)} | in mine not panel {len(mk_ - pk)} | in panel not mine {len(pk - mk_)}")
res["rowset"] = dict(mine=len(set(zip(A_set["symbol"], A_set["event_date"]))), panel=len(pk), mine_not_panel=len(set(zip(A_set["symbol"], A_set["event_date"])) - pk), panel_not_mine=len(pk - set(zip(A_set["symbol"], A_set["event_date"]))))
extra_in_mine = A_set[[(s, e) not in pk for s, e in zip(A_set["symbol"], A_set["event_date"])]]
print("sample of releases measurable in raw but absent from panel:\n", extra_in_mine.head(8)[["symbol", "event_date", "reaction_date", "session"]].to_string())
print("their reaction-date range:", extra_in_mine["reaction_date"].min(), extra_in_mine["reaction_date"].max(), "| symbols:", extra_in_mine["symbol"].nunique())

# ------------------------------------------------------------------ B. targets / filters on every panel row
pm = measure(panel)
assert pm["meas"].all(), "panel rows that are not measurable in raw"
tm1_mine = pm["P"]; tm1_theirs = dn(panel["tm1"].values)
y_mine = np.abs(pm["ret"]) * 100
print("\nALL panel rows:", len(panel))
print("tm1 exact:", int((tm1_mine == tm1_theirs).sum()), "/", len(panel))
print("ret max abs diff:", float(np.max(np.abs(pm["ret"] - panel["ret"].values))), "| y_move max abs diff:", float(np.max(np.abs(y_mine - panel["y_move"].values))),
      "| vol_R max diff:", float(np.max(np.abs(pm["volR"] - panel["vol_R"].values))), "| price max diff:", float(np.max(np.abs(pm["priceP"] - panel["price"].values))))
print("dte exact:", int(((pm["R"] - tm1_mine) == panel["dte"].values).sum()), "/", len(panel))
# adv63
n = len(panel); adv = np.full(n, np.nan); nfin = np.zeros(n, int)
for k in range(n):
    jP = pm["jP"][k]; lo = max(jP - 62, blk_start[pm["code"][k]])
    dv = bcl[lo:jP + 1] * bvo[lo:jP + 1]
    f = np.isfinite(dv); nfin[k] = f.sum()
    if nfin[k] > 0: adv[k] = np.median(dv[f])
adv_ok = np.where(nfin >= 40, adv, np.nan)
a, b = adv_ok, panel["adv63"].values; both = np.isfinite(a) & np.isfinite(b)
print("adv63: NaN-pattern mismatches", int((np.isfinite(a) != np.isfinite(b)).sum()), "| compared", int(both.sum()), "| max abs diff", float(np.max(np.abs(a[both] - b[both]))), "| n exactly equal", int((a[both] == b[both]).sum()))
inpop = (np.abs(pm["ret"]) < 1.5) & (pm["volR"] > 0) & (pm["priceP"] >= 5) & (nfin >= 40) & (adv >= 2e6) & (pm["R"] >= dn(pd.Timestamp("2016-10-03")))
agree = inpop == panel["in_pop"].values
print("in_pop agreement:", int(agree.sum()), "/", n, f"({agree.mean() * 100:.4f}%) | mine True {int(inpop.sum())} theirs True {int(panel['in_pop'].sum())}")
if not agree.all():
    bad = panel[~agree][["symbol", "reaction_date", "in_pop", "price", "adv63", "ret"]].assign(mine=inpop[~agree], adv_mine=adv[~agree], nfin=nfin[~agree])
    print(bad.head(20).to_string())
res["B"] = dict(n=n, tm1_exact=int((tm1_mine == tm1_theirs).sum()), y_move_maxdiff=float(np.max(np.abs(y_mine - panel["y_move"].values))), in_pop_agree=int(agree.sum()))

# ------------------------------------------------------------------ C. IV fields on every panel row
iv = iv_table()
ic = iv["symbol"].map(cmap)
iv = iv[ic.notna()]
ikey = ic[ic.notna()].values.astype(np.int64) * BIG + iv["dn"].values
oo = np.argsort(ikey); ikey = ikey[oo]; ival = iv["iv"].values[oo]


def ilook(keys):
    j = np.minimum(np.searchsorted(ikey, keys), len(ikey) - 1)
    ok = ikey[j] == keys
    return np.where(ok, ival[j], np.nan)


code, R, i = pm["code"], pm["R"], pm["i"]
ivT = ilook(code * BIG + tm1_mine); ivR = ilook(code * BIG + R)
ycr = ivR / ivT
dte = (R - tm1_mine).astype(float)
B1 = SQ2PI * ivT * np.sqrt(dte / 365.0)
ivpre = np.full(n, np.nan); off_used = np.full(n, 99)
for off in (0, 1, -1, 2, -2):
    j = i - 25 + off
    okj = (j >= 0) & (j <= i - 1)
    v = np.where(okj, ilook(code * BIG + spy[np.clip(j, 0, len(spy) - 1)]), np.nan)
    take = np.isnan(ivpre) & np.isfinite(v)
    ivpre[take] = v[take]; off_used[take] = off
B1x = SQ2PI * np.sqrt(np.maximum(ivT ** 2 * 30 - ivpre ** 2 * 29, ivT ** 2 * dte) / 365.0)
print("\nIV fields (all panel rows):")
cres = {}
for nm, mine, th in [("iv(T-1)", ivT, panel["iv"].values), ("iv_R", ivR, panel["iv_R"].values), ("y_crush", ycr, panel["y_crush"].values), ("B1", B1, panel["B1"].values),
                     ("iv_pre", ivpre, panel["iv_pre"].values), ("B1x", B1x, panel["B1x"].values)]:
    both = np.isfinite(mine) & np.isfinite(th)
    mis = np.isfinite(mine) != np.isfinite(th)
    d = np.abs(mine[both] - th[both])
    print(f"  {nm:8s} finite mine {int(np.isfinite(mine).sum()):5d} theirs {int(np.isfinite(th).sum()):5d} | compared {int(both.sum()):5d} | NaN-pattern mismatches {int(mis.sum()):3d} | max abs diff {d.max() if len(d) else 0:.3g} | n>=1e-6: {int((d >= 1e-6).sum())}")
    cres[nm] = dict(finite_mine=int(np.isfinite(mine).sum()), finite_theirs=int(np.isfinite(th).sum()), nan_mis=int(mis.sum()), max_diff=float(d.max()) if len(d) else 0.0)
    if mis.any():
        print("     examples:", panel.loc[mis, ["symbol", "reaction_date"]].head(5).values.tolist(), "mine", mine[mis][:5], "theirs", th[mis][:5])
print("  iv_pre offsets used (rows with iv_pre):", {int(k): int(v) for k, v in zip(*np.unique(off_used[off_used < 99], return_counts=True))})
res["C"] = cres

# ------------------------------------------------------------------ D. prev_med8 / n_prev on every panel row
valid_ev = mm_ok.sort_values(["symbol", "event_date"], kind="stable").drop_duplicates(["symbol", "Rn"], keep="first")       # validity first, then skip repeated R
valid_ev_v2 = rk.sort_values(["symbol", "event_date"], kind="stable").drop_duplicates(["symbol", "Rn"], keep="first")
valid_ev_v2 = valid_ev_v2[valid_ev_v2["meas"] & (valid_ev_v2["ret"].abs() < 1.5) & (valid_ev_v2["volR"] > 0)]               # skip repeated R first, then validity
print("\nvalid history events: variant1", len(valid_ev), "variant2", len(valid_ev_v2))
out = {}
for nm, VE in (("v1", valid_ev), ("v2", valid_ev_v2)):
    med = np.full(n, np.nan); npv = np.zeros(n, int)
    grp = {s: (g["event_date"].values, np.abs(g["ret"].values) * 100) for s, g in VE.groupby("symbol")}
    psym = panel["symbol"].values; pev = panel["event_date"].values
    for k in range(n):
        g = grp.get(psym[k])
        if g is None: continue
        E, M = g
        kk = np.searchsorted(E, pev[k], side="left")
        last = M[max(0, kk - 8):kk]
        npv[k] = len(last)
        if len(last): med[k] = np.median(last)
    both = np.isfinite(med) & np.isfinite(panel["prev_med8"].values)
    d = np.abs(med[both] - panel["prev_med8"].values[both])
    print(f"prev_med8 [{nm}]: finite mine {int(np.isfinite(med).sum())} theirs {int(np.isfinite(panel['prev_med8']).sum())} | NaN-pattern mismatches {int((np.isfinite(med) != np.isfinite(panel['prev_med8'].values)).sum())} | max abs diff {d.max():.3g} | n>=1e-6: {int((d >= 1e-6).sum())} | n_prev mismatches {int((npv != panel['n_prev'].values).sum())}")
    out[nm] = dict(max_diff=float(d.max()), n_bad=int((d >= 1e-6).sum()), n_prev_mis=int((npv != panel["n_prev"].values).sum()), nan_mis=int((np.isfinite(med) != np.isfinite(panel["prev_med8"].values)).sum()))
    if nm == "v1" and (out[nm]["n_bad"] or out[nm]["n_prev_mis"]):
        bad = np.where(((np.abs(med - panel["prev_med8"].values) >= 1e-6) | (npv != panel["n_prev"].values)))[0]
        print(pd.DataFrame(dict(symbol=psym[bad], event_date=pev[bad], mine=med[bad], theirs=panel["prev_med8"].values[bad], n_mine=npv[bad], n_theirs=panel["n_prev"].values[bad])).head(15).to_string())
res["D"] = out
json.dump(res, open(f"{OUT}/x_full_result.json", "w"), indent=1, default=str)
