"""T1 - targets and IV benchmarks recomputed from raw files for 60 random population rows (seed 7)."""
import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

panel = load_panel()
pop = panel[panel["in_pop"]].reset_index(drop=True)
rng = np.random.RandomState(7)
IVSTART = pd.Timestamp("2024-08-14")
is_c = pop["y_crush"].notna().values
is_era = (pop["reaction_date"] >= IVSTART).values
idxA = np.where(is_c)[0]
idxB = np.where(~is_c & is_era)[0]
idxC = np.where(~is_c & ~is_era)[0]
pick = np.concatenate([rng.choice(idxA, 30, replace=False), rng.choice(idxB, 15, replace=False), rng.choice(idxC, 15, replace=False)])
S = pop.iloc[pick].copy()
S["cat"] = ["finite_crush"] * 30 + ["iv_era_no_crush"] * 15 + ["pre_iv_era"] * 15
print("sample", len(S), "finite y_crush:", int(S.y_crush.notna().sum()), "with B1x:", int(S.B1x.notna().sum()))

spy = spy_dates()
bars = read_bars(S.symbol.unique())
iv = iv_table()
iv = iv[iv.symbol.isin(S.symbol.unique())]
bd = {s: dict(zip(g["dn"].values, g["close"].values)) for s, g in bars.groupby("symbol")}
ivd = {s: dict(zip(g["dn"].values, g["iv"].values)) for s, g in iv.groupby("symbol")}

rows = []
for _, r in S.iterrows():
    s = r.symbol; R = int(dn(r.reaction_date))
    i = int(np.searchsorted(spy, R))
    assert spy[i] == R, ("R not an SPY session", s, R)
    t1 = spy[i - 1]
    dte = float(R - t1)
    cb = bd.get(s, {})
    cR, cT = cb.get(R, np.nan), cb.get(t1, np.nan)
    y_move = abs(cR / cT - 1) * 100 if np.isfinite(cR) and np.isfinite(cT) else np.nan
    ivs = ivd.get(s, {})
    ivT, ivR = ivs.get(t1, np.nan), ivs.get(R, np.nan)
    y_crush = ivR / ivT if np.isfinite(ivT) and np.isfinite(ivR) else np.nan
    B1 = SQ2PI * ivT * np.sqrt(dte / 365.0) if np.isfinite(ivT) else np.nan
    # iv_pre: SPY session 25 sessions before R; fallback offsets +1,-1,+2,-2 (never later than T-1)
    ivpre = np.nan; used = None
    for off in (0, 1, -1, 2, -2):
        j = i - 25 + off
        if j < 0 or j > i - 1:
            continue
        v = ivs.get(spy[j], np.nan)
        if np.isfinite(v):
            ivpre, used = v, off; break
    if np.isfinite(ivT) and np.isfinite(ivpre):
        B1x = SQ2PI * np.sqrt(max(ivT ** 2 * 30 - ivpre ** 2 * 29, ivT ** 2 * dte) / 365.0)
    else:
        B1x = np.nan
    rows.append(dict(symbol=s, reaction_date=ts(R), cat=r["cat"], tm1_mine=ts(t1), tm1_theirs=r.tm1,
                     y_move_mine=y_move, y_move_theirs=r.y_move, y_crush_mine=y_crush, y_crush_theirs=r.y_crush,
                     B1_mine=B1, B1_theirs=r.B1, iv_pre_mine=ivpre, iv_pre_theirs=r.iv_pre, pre_off=used,
                     B1x_mine=B1x, B1x_theirs=r.B1x, dte_mine=dte, dte_theirs=r.dte,
                     iv_mine=ivT, iv_theirs=r.iv, iv_R_mine=ivR, iv_R_theirs=r.iv_R))
D = pd.DataFrame(rows)

summary = {}
bad = []
for f in ["y_move", "y_crush", "B1", "iv_pre", "B1x", "dte", "iv", "iv_R"]:
    a, b = D[f + "_mine"].values, D[f + "_theirs"].values
    both = np.isfinite(a) & np.isfinite(b)
    nanmis = np.isfinite(a) != np.isfinite(b)
    diff = np.abs(a - b)
    mx = float(np.nanmax(diff[both])) if both.any() else 0.0
    summary[f] = dict(n_compared=int(both.sum()), n_nan_pattern_mismatch=int(nanmis.sum()), max_abs_diff=mx,
                      n_both_nan=int((~np.isfinite(a) & ~np.isfinite(b)).sum()))
    for k in np.where(nanmis | (both & (diff >= 1e-6)))[0]:
        bad.append((D.symbol[k], str(D.reaction_date[k].date()), f, a[k], b[k]))
tm_ok = bool((D.tm1_mine == D.tm1_theirs).all())
summary["tm1"] = dict(n_compared=len(D), n_exact_match=int((D.tm1_mine == D.tm1_theirs).sum()))
for k in np.where(D.tm1_mine != D.tm1_theirs)[0]:
    bad.append((D.symbol[k], str(D.reaction_date[k].date()), "tm1", str(D.tm1_mine[k].date()), str(D.tm1_theirs[k].date())))
print(json.dumps(summary, indent=1))
print("iv_pre fallback offsets used among rows with iv:", D.loc[D.iv_pre_mine.notna(), "pre_off"].value_counts().to_dict())
print("n mismatches:", len(bad)); print("first mismatches:", bad[:12])
passed = tm_ok and not bad
print("T1", "PASS" if passed else "FAIL")
D.to_csv(f"{OUT}/t1_rows.csv", index=False)
json.dump(dict(summary=summary, bad=[list(map(str, b)) for b in bad], passed=passed, n=len(D),
               n_finite_crush=int(D.y_crush_theirs.notna().sum()), n_B1x=int(D.B1x_theirs.notna().sum())), open(f"{OUT}/t1_result.json", "w"), indent=1)
