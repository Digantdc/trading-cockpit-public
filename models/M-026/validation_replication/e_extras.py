"""EXTRAS beyond T1-T5: BH/decision reproduction, B1k scalar, half-normal quantiles, K0/K1/K2 crush baselines, coverage, S1-vs-A3."""
import sys, json, glob, re
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
from scipy import stats

panel = load_panel()
pop = population_rid(panel)
fam = {}
for f in ("p1", "p2"):
    fam[f] = pd.concat([pd.read_parquet(p) for p in sorted(glob.glob(f"{FOLDS}/{f}_*.parquet")) if re.search(r"\d{4}-\d{2}-\d{2}\.parquet$", p)], ignore_index=True)
F = fam["p1"].merge(fam["p2"].drop(columns=["cutoff"]), on="rid", how="left").merge(pop.reset_index()[["rid", "symbol", "reaction_date", "y_move", "y_crush", "B1", "B1x", "iv", "iv_pre", "iv_runup", "prev_crush_med", "n_prev_crush", "sector", "size"]], on="rid", how="left")
iso = F["reaction_date"].dt.isocalendar(); F["cl"] = (iso["year"].astype(int) * 100 + iso["week"].astype(int)).values
R = json.load(open(RESULTS))
T = pd.DataFrame(R["tests"])

# ---------------- E1: p, BH and the decision rule from replicated numbers
def cr1(d, cl):
    n = len(d); db = d.mean(); g = pd.Series(d - db).groupby(cl).sum().values; G = len(g)
    se = np.sqrt((g ** 2).sum() / n ** 2 * G / (G - 1)); return db, se, db / se, G
WIN = {"headline_2024+": pd.Timestamp("2024-01-01"), "iv_era_2025+": pd.Timestamp("2025-01-01")}
def loss(m, metric, y):
    if metric == "MAE": return np.abs(y - F[f"{m}_pt"].values)
    return sum(np.maximum(q * (y - F[f"{m}_{t}"].values), (q - 1) * (y - F[f"{m}_{t}"].values)) for q, t in zip((.25, .5, .75), ("q25", "q50", "q75"))) / 3
rows = []
for _, t in T.iterrows():
    y = F[t["target"]].values; m = (F["reaction_date"] >= WIN[t["window"]]).values
    a, b = loss(t["model"], t["metric"], y), loss(t["baseline"], t["metric"], y)
    ok = m & np.isfinite(y) & np.isfinite(a) & np.isfinite(b)
    db, se, tt, G = cr1((a - b)[ok], F["cl"].values[ok])
    rows.append(dict(p=2 * stats.t.sf(abs(tt), G - 1), rel=1 - a[ok].sum() / b[ok].sum(), t=tt))
M = pd.DataFrame(rows)
def bh(p):
    p = np.asarray(p); n = len(p); o = np.argsort(p); r = p[o] * n / (np.arange(n) + 1)
    r = np.minimum.accumulate(r[::-1])[::-1]; out = np.empty(n); out[o] = np.minimum(r, 1); return out
M["p_bh"] = bh(M["p"].values)
print("E1 p-values: max |p_mine - p_theirs| =", float(np.abs(M["p"] - T["p"]).max()), "(theirs rounded to 6dp) | max |p_bh diff| =", float(np.abs(M["p_bh"] - T["p_bh"]).max()), "| family size", len(T), "(meta says", R["meta"]["n_tests_bh_family"], ")")
for nm, rule in (("p_bh<.05 & rel>=2%", (M["p_bh"] < .05) & (M["rel"] >= .02)), ("p_bh<.05 & rel>0", (M["p_bh"] < .05) & (M["rel"] > 0))):
    print(f"   'beats' flag agreement with [{nm}]:", int((rule.values == T["beats"].values).sum()), "/", len(T))
key = lambda w, tg, m, b, me: ((T.window == w) & (T.target == tg) & (T.model == m) & (T.baseline == b) & (T.metric == me)).values.argmax()
iv = [key("iv_era_2025+", "y_move", "S1", b, me) for b in ("B1", "B1k", "B1x") for me in ("MAE", "pinball")]
s1_all = bool(((M.loc[iv, "p_bh"] < .05) & (M.loc[iv, "rel"] >= .02)).all())
ch = [key("headline_2024+", "y_move", "A3", b, "MAE") for b in ("B2", "B3")]
ch_all = bool(((M.loc[ch, "p_bh"] < .05) & (M.loc[ch, "rel"] > 0)).all())
ko = [key("iv_era_2025+", "y_crush", "KO", b, "MAE") for b in ("K0", "K1", "K2")]
ko_all = bool(((M.loc[ko, "p_bh"] < .05) & (M.loc[ko, "rel"] >= .02)).all())
print("   decision from my numbers: s1_beats_all_iv_benchmarks", s1_all, "| champion_beats_B2_B3", ch_all, "| ko_beats_all", ko_all, "| theirs:", {k: R["decision"][k] for k in ("s1_beats_all_iv_benchmarks", "champion_beats_B2_and_B3", "ko_beats_all_crush_baselines")})
print("   S1 vs B1k MAE rel =", round(float(M.loc[key('iv_era_2025+','y_move','S1','B1k','MAE'), 'rel']), 4), "| S1 vs B1k pinball rel =", round(float(M.loc[key('iv_era_2025+','y_move','S1','B1k','pinball'), 'rel']), 4), "| KO vs K1 MAE p_bh =", round(float(M.loc[key('iv_era_2025+','y_crush','KO','K1','MAE'), 'p_bh']), 4))

# ---------------- E2: B1k scalar per fold + half-normal quantile constants
print("\nE2 B1k scalar k per fold (B1k_pt/B1_pt must be constant within a fold; recompute as the MAE-optimal scalar on IV-era training events)")
z = stats.norm.ppf([(1 + p) / 2 for p in (.25, .5, .75)])
for f in sorted(glob.glob(f"{FOLDS}/p1_*.parquet")):
    cut = re.search(r"p1_(\d{4}-\d{2}-\d{2})\.parquet$", f)
    if not cut: continue
    cut = cut.group(1); c = pd.Timestamp(cut)
    X = F[F["cutoff"].astype(str).str[:10] == cut]
    if X["B1k_pt"].notna().sum() == 0:
        continue
    r = (X["B1k_pt"] / X["B1_pt"]).dropna()
    k_th = float(r.median())
    tr = pop[(pop["reaction_date"] < c - pd.Timedelta(days=7)) & pop["B1"].notna() & pop["y_move"].notna()]
    ratio = (tr["y_move"] / tr["B1"]).values; w = tr["B1"].values
    cand = np.sort(np.unique(ratio)); obj = lambda k: np.sum(np.abs(tr["y_move"].values - k * w))
    o = np.argsort(ratio); cw = np.cumsum(w[o]); k_my = float(ratio[o][np.searchsorted(cw, cw[-1] / 2)])
    # quantile constants
    hq = [np.nanmax(np.abs(X[f"B1_q{q}"] - X["B1_pt"] / SQ2PI * zz) / (X["B1_pt"] / SQ2PI)) for q, zz in zip(("25", "50", "75"), z)]
    print(f"  {cut}: n_test_B1k={len(r)} k_const_spread={float(r.max() - r.min()):.2e} k_theirs={k_th:.6f} k_mine={k_my:.6f} diff={abs(k_th - k_my):.2e} n_train_iv={len(tr)} obj(theirs)-obj(mine)={obj(k_th) - obj(k_my):.3g} | half-normal q-const max rel dev (B1 q25/q50/q75) = {hq[0]:.1e} {hq[1]:.1e} {hq[2]:.1e}")

# ---------------- E3: crush baselines K0 / K1 / K2 on p2 folds
print("\nE3 crush baselines (p2 folds)")
worst = dict(K0=0.0, K1=0.0, K2=0.0); nK1 = 0
for f in sorted(glob.glob(f"{FOLDS}/p2_*.parquet")):
    cut = re.search(r"p2_(\d{4}-\d{2}-\d{2})\.parquet$", f)
    if not cut: continue
    cut = cut.group(1); c = pd.Timestamp(cut)
    X = F[F["cutoff"].astype(str).str[:10] == cut]
    trn = pop[(pop["reaction_date"] < c - pd.Timedelta(days=7)) & pop["y_crush"].notna()]
    k0 = float(trn["y_crush"].median()) if len(trn) else np.nan
    k1 = np.where(X["n_prev_crush"].values >= 2, X["prev_crush_med"].values, k0)
    k2 = (X["iv_pre"] / X["iv"]).values
    for nm, mine, th in (("K0", np.full(len(X), k0), X["K0_pt"].values), ("K1", k1, X["K1_pt"].values), ("K2", k2, X["K2_pt"].values)):
        both = np.isfinite(mine) & np.isfinite(th)
        d = np.abs(mine[both] - th[both]).max() if both.any() else 0.0
        worst[nm] = max(worst[nm], float(d))
        if nm != "K0" and (np.isfinite(mine) != np.isfinite(th)).any(): print("   NaN-pattern mismatch", cut, nm, int((np.isfinite(mine) != np.isfinite(th)).sum()))
    nK1 += int((X["n_prev_crush"].values >= 2).sum())
    print(f"  {cut}: n_train_crush={len(trn)} K0 mine={k0:.6f} theirs={X['K0_pt'].iloc[0]:.6f}")
print("  max abs diff over all p2 folds:", worst, "| rows using the name's own history (n_prev_crush>=2):", nK1)

# ---------------- E4: coverage numbers + E5: does IV add anything over the move-only A3?
print("\nE4 coverage of [q25,q75] (target 50%):")
def cover(m, mask):
    y = F["y_move"].values; lo, hi = F[f"{m}_q25"].values, F[f"{m}_q75"].values
    ok = mask & np.isfinite(y) & np.isfinite(lo) & np.isfinite(hi); return float(((y >= lo) & (y <= hi))[ok].mean()), int(ok.sum())
yr = F["reaction_date"].dt.year.values
hd = (F["reaction_date"] >= "2024-01-01").values; ie = (F["reaction_date"] >= "2025-01-01").values
b = R["bands"]
print("  A3 headline:", cover("A3", hd), "theirs", b["headline_by_year"]["A3"]["cover_q25_q75"], "| by year", {int(y_): round(cover("A3", hd & (yr == y_))[0], 6) for y_ in (2024, 2025, 2026)}, "theirs", {k: v["cover"] for k, v in b["headline_by_year"]["A3"]["by"].items()})
print("  S1 IV-era  :", cover("S1", ie), "theirs", b["iv_era"]["S1"]["cover_q25_q75"], "| by year", {int(y_): round(cover("S1", ie & (yr == y_))[0], 6) for y_ in (2025, 2026)}, "theirs", {k: v["cover"] for k, v in b["iv_era"]["S1"]["by"].items()})
print("\nE5 paired test in IV era (n finite): is the stacked IV model S1 better than the move-only A3?")
for metric in ("MAE", "pinball"):
    y = F["y_move"].values
    a, c_ = loss("S1", metric, y), loss("A3", metric, y)
    ok = ie & np.isfinite(y) & np.isfinite(a) & np.isfinite(c_)
    db, se, tt, G = cr1((a - c_)[ok], F["cl"].values[ok])
    print(f"  S1 - A3 {metric}: n={int(ok.sum())} mean S1={a[ok].mean():.6f} A3={c_[ok].mean():.6f} diff={db:+.6f} t={tt:+.2f} rel(S1 vs A3)={1 - a[ok].sum() / c_[ok].sum():+.4f}")
