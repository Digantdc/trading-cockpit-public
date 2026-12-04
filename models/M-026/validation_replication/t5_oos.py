"""T5 - out-of-sample integrity: fold windows, then B3_q50 recomputed from training rows for the 2025-04-01 fold."""
import sys, json, glob, os, re
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

panel = load_panel()
pop = population_rid(panel)
files = sorted(glob.glob(f"{FOLDS}/p[12]_*.parquet"))
files = [f for f in files if re.search(r"p[12]_\d{4}-\d{2}-\d{2}\.parquet$", f)]
rows, viol = [], []
for f in files:
    fam, cut = re.search(r"(p[12])_(\d{4}-\d{2}-\d{2})\.parquet$", f).groups()
    c = pd.Timestamp(cut); nxt = c + pd.DateOffset(months=3)
    fd = pd.read_parquet(f, columns=["rid", "cutoff"])
    rd = pop.loc[fd["rid"].values, "reaction_date"].values
    lo_ok = rd >= np.datetime64(c); hi_ok = rd < np.datetime64(nxt)
    cut_col_ok = (fd["cutoff"].astype(str).str[:10] == cut).all()
    rows.append(dict(file=os.path.basename(f), n=len(fd), min_R=str(pd.Timestamp(rd.min()).date()), max_R=str(pd.Timestamp(rd.max()).date()), next_cut=str(nxt.date()),
                     n_before_cutoff=int((~lo_ok).sum()), n_after_next=int((~hi_ok).sum()), cutoff_col_ok=bool(cut_col_ok), rid_unique=bool(fd["rid"].is_unique)))
D = pd.DataFrame(rows)
pd.set_option("display.width", 250)
print(D.to_string())
part1 = bool(((D["n_before_cutoff"] == 0) & (D["n_after_next"] == 0) & D["cutoff_col_ok"] & D["rid_unique"]).all())
print("files checked:", len(D), "| rows:", int(D["n"].sum()), "| total violations:", int(D["n_before_cutoff"].sum() + D["n_after_next"].sum()), "| last p1/p2 fold ends:", D["next_cut"].iloc[-1], "| part1", "PASS" if part1 else "FAIL")
# coverage: every population row in a fold window appears exactly once
for fam, lo in (("p1", "2021-01-01"), ("p2", "2025-01-01")):
    rids = np.concatenate([pd.read_parquet(f, columns=["rid"])["rid"].values for f in files if os.path.basename(f).startswith(fam + "_")])
    exp = set(np.where((pop["reaction_date"] >= pd.Timestamp(lo)).values)[0])
    print(f"coverage {fam}: rids {len(rids)} unique {len(set(rids))} | expected pop rows R>={lo}: {len(exp)} | equal sets: {set(rids) == exp}")


def b3_q50(train, row_sector, row_size, min_n=30):
    cell = train[(train["sector"] == row_sector) & (train["size"] == row_size)]["y_move"].values
    if len(cell) >= min_n:
        return float(np.median(cell)), "cell", len(cell)
    sec = train[train["sector"] == row_sector]["y_move"].values
    if len(sec) >= min_n:
        return float(np.median(sec)), "sector", len(sec)
    return float(np.median(train["y_move"].values)), "all", len(train)


def fold_check(cut, rows_idx=None):
    c = pd.Timestamp(cut)
    train = pop[pop["reaction_date"] < c - pd.Timedelta(days=7)]
    fd = pd.read_parquet(f"{FOLDS}/p1_{cut}.parquet")
    if rows_idx is not None:
        fd = fd.iloc[rows_idx]
    res = []
    for rid, th in zip(fd["rid"].values, fd["B3_q50"].values):
        r = pop.loc[rid]
        m, lvl, k = b3_q50(train, r["sector"], r["size"])
        res.append((int(rid), r["symbol"], r["reaction_date"], r["sector"], r["size"], lvl, k, m, th))
    return pd.DataFrame(res, columns=["rid", "symbol", "reaction_date", "sector", "size", "level", "k_train", "b3_mine", "b3_theirs"]), len(train)


cut = "2025-04-01"
fd = pd.read_parquet(f"{FOLDS}/p1_{cut}.parquet")
rng = np.random.RandomState(7)
pick = np.sort(rng.choice(len(fd), 20, replace=False))
S, ntr = fold_check(cut, pick)
S["diff"] = (S["b3_mine"] - S["b3_theirs"]).abs()
print(f"\nfold {cut}: training rows (R < {pd.Timestamp(cut) - pd.Timedelta(days=7):%Y-%m-%d}) = {ntr}; 20 random fold rows")
print(S.to_string())
print("levels used:", S["level"].value_counts().to_dict(), "| max abs diff (20 rows):", S["diff"].max())
part2 = bool(S["diff"].max() < 1e-9)
# extra: whole fold and all p1 folds
ex = []
for f in sorted(glob.glob(f"{FOLDS}/p1_*.parquet")):
    m = re.search(r"p1_(\d{4}-\d{2}-\d{2})\.parquet$", f)
    if not m: continue
    E, n_tr = fold_check(m.group(1))
    ex.append(dict(cutoff=m.group(1), n=len(E), n_train=n_tr, max_diff=float((E["b3_mine"] - E["b3_theirs"]).abs().max()), levels=E["level"].value_counts().to_dict()))
X = pd.DataFrame(ex)
print("\nEXTRA - B3_q50 for ALL rows of ALL p1 folds:")
print(X.to_string())
print("all-folds max diff:", X["max_diff"].max(), "rows:", int(X["n"].sum()))
print("T5", "PASS" if (part1 and part2) else "FAIL", "| part1", part1, "| part2", part2)
json.dump(dict(part1=part1, part2=part2, n_files=len(D), n_rows=int(D["n"].sum()), violations=int(D["n_before_cutoff"].sum() + D["n_after_next"].sum()),
               b3_20_max_diff=float(S["diff"].max()), b3_all_folds_max_diff=float(X["max_diff"].max()), b3_all_rows=int(X["n"].sum())), open(f"{OUT}/t5_result.json", "w"), indent=1)
