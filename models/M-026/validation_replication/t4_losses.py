"""T4 - headline / IV-era losses recomputed from the fold prediction files joined to the population on rid."""
import sys, json, glob, os
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

panel = load_panel()
pop = population_rid(panel)                     # rid = row number after stable sort by (reaction_date, symbol)
print("population rows", len(pop), "| (reaction_date, symbol) unique:", not pop.duplicated(["reaction_date", "symbol"]).any())

fam = {}
for f in ("p1", "p2"):
    parts = [pd.read_parquet(p) for p in sorted(glob.glob(f"{FOLDS}/{f}_*.parquet"))]
    fam[f] = pd.concat(parts, ignore_index=True)
    print(f, "files", len(parts), "rows", len(fam[f]), "rid unique:", fam[f]["rid"].is_unique)
F = fam["p1"].merge(fam["p2"].drop(columns=["cutoff"]), on="rid", how="outer", suffixes=("", "_p2"))
F = F.merge(pop[["symbol", "reaction_date", "y_move", "y_crush"]].reset_index(), on="rid", how="left")
assert F["reaction_date"].notna().all()
iso = F["reaction_date"].dt.isocalendar()
F["cl"] = (iso["year"].astype(int) * 100 + iso["week"].astype(int)).values
WIN = {"headline_2024+": pd.Timestamp("2024-01-01"), "iv_era_2025+": pd.Timestamp("2025-01-01")}
QS = (0.25, 0.5, 0.75)


def loss(model, metric, y):
    if metric == "MAE":
        return np.abs(y - F[f"{model}_pt"].values)
    L = 0.0
    for q, tag in zip(QS, ("q25", "q50", "q75")):
        u = y - F[f"{model}_{tag}"].values
        L = L + np.maximum(q * u, (q - 1) * u)
    return L / len(QS)


def cr1_t(d, cl):
    n = len(d); dbar = d.mean()
    g = pd.Series(d - dbar).groupby(cl).sum().values
    G = len(g)
    var = (g ** 2).sum() / n ** 2 * G / (G - 1)
    return dbar, np.sqrt(var), dbar / np.sqrt(var), G


def run(t):
    y = F["y_move" if t["target"] == "y_move" else "y_crush"].values
    m = (F["reaction_date"] >= WIN[t["window"]]).values
    lm, lb = loss(t["model"], t["metric"], y), loss(t["baseline"], t["metric"], y)
    ok = m & np.isfinite(y) & np.isfinite(lm) & np.isfinite(lb)
    a, b, cl = lm[ok], lb[ok], F["cl"].values[ok]
    d = a - b
    dbar, se, tt, G = cr1_t(d, cl)
    return dict(n=int(ok.sum()), loss_model=a.mean(), loss_base=b.mean(), rel=1 - a.sum() / b.sum(), mean_diff=dbar, se=se, t=tt, G=G)


R = json.load(open(RESULTS))["tests"]
required = [("headline_2024+", "y_move", "A3", "B2", "MAE"), ("headline_2024+", "y_move", "A3", "B3", "MAE"),
            ("iv_era_2025+", "y_move", "A3", "B1k", "MAE"), ("iv_era_2025+", "y_move", "A3", "B1x", "MAE"),
            ("iv_era_2025+", "y_move", "A3", "B1k", "pinball"), ("iv_era_2025+", "y_crush", "KO", "K1", "MAE"),
            ("iv_era_2025+", "y_crush", "KG", "K1", "MAE")]
rows = []
for t in R:
    mine = run(t)
    key = (t["window"], t["target"], t["model"], t["baseline"], t["metric"])
    rows.append(dict(key=" ".join(key), required=key in required, n_mine=mine["n"], n_theirs=t["n"],
                     d_loss_model=abs(mine["loss_model"] - t["loss_model"]), d_loss_base=abs(mine["loss_base"] - t["loss_base"]),
                     d_rel=abs(mine["rel"] - t["rel_improvement"]), d_mean_diff=abs(mine["mean_diff"] - t["mean_diff"]),
                     d_se=abs(mine["se"] - t["se"]), d_t=abs(mine["t"] - t["t"]), G_mine=mine["G"], G_theirs=t.get("G_weeks"),
                     loss_model=mine["loss_model"], loss_base=mine["loss_base"], rel=mine["rel"], t_mine=mine["t"], t_theirs=t["t"]))
D = pd.DataFrame(rows)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print("\nREQUIRED (7 comparisons):")
print(D[D["required"]][["key", "n_mine", "n_theirs", "loss_model", "loss_base", "rel", "t_mine", "t_theirs", "d_loss_model", "d_loss_base", "d_rel", "d_t"]].to_string(float_format=lambda x: f"{x:.6g}"))
req = D[D["required"]]
ok_req = (req["n_mine"] == req["n_theirs"]).all() and (req[["d_loss_model", "d_loss_base", "d_rel"]].max().max() < 1e-6) and (req["d_t"].max() < 1e-3)
print("required: max |d mean loss| model/base:", req["d_loss_model"].max(), req["d_loss_base"].max(), "| max |d rel|:", req["d_rel"].max(), "| max |d t|:", req["d_t"].max(), "| n all equal:", bool((req["n_mine"] == req["n_theirs"]).all()))
print("ALL 53 tests: n equal:", bool((D["n_mine"] == D["n_theirs"]).all()), "| G equal:", bool((D["G_mine"] == D["G_theirs"]).all()),
      "| max d_loss_model", D["d_loss_model"].max(), "| max d_loss_base", D["d_loss_base"].max(), "| max d_rel", D["d_rel"].max(),
      "| max d_mean_diff", D["d_mean_diff"].max(), "| max d_se", D["d_se"].max(), "| max d_t", D["d_t"].max())
all_ok = (D["n_mine"] == D["n_theirs"]).all() and D[["d_loss_model", "d_loss_base", "d_rel"]].max().max() < 1e-6 and D["d_t"].max() < 1e-3
print("T4 required", "PASS" if ok_req else "FAIL", "| all 53", "PASS" if all_ok else "FAIL")
worst = D.sort_values("d_t", ascending=False).head(5)[["key", "d_t", "d_rel", "d_loss_model"]]
print("worst by d_t:\n", worst.to_string())
D.to_csv(f"{OUT}/t4_tests.csv", index=False)
json.dump(dict(required_pass=bool(ok_req), all_pass=bool(all_ok), max_d_loss=float(max(req["d_loss_model"].max(), req["d_loss_base"].max())), max_d_rel=float(req["d_rel"].max()), max_d_t=float(req["d_t"].max()),
               all_max_d_loss=float(max(D["d_loss_model"].max(), D["d_loss_base"].max())), all_max_d_rel=float(D["d_rel"].max()), all_max_d_t=float(D["d_t"].max())), open(f"{OUT}/t4_result.json", "w"), indent=1)

# --- rid alignment sanity: fold baselines must equal the panel features on the same rows
chk = F.merge(pop[["B1", "prev_med8", "b2_q25", "b2_q50", "b2_q75"]].reset_index(), on="rid", how="left")
for a, bcol in [("B1_pt", "B1"), ("B2_pt", "prev_med8"), ("B2_q25", "b2_q25"), ("B2_q50", "b2_q50"), ("B2_q75", "b2_q75")]:
    x, z = chk[a].values, chk[bcol].values; both = np.isfinite(x) & np.isfinite(z)
    print(f"rid alignment: {a} vs panel {bcol}: compared {int(both.sum())}, max abs diff {np.max(np.abs(x[both] - z[both])):.3g}, NaN-pattern mismatches {int((np.isfinite(x) != np.isfinite(z)).sum())}")
