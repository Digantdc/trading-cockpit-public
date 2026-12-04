"""Small closing checks: (a) T4 differences are 6-dp JSON rounding; (b) B2 NaN pattern == n_prev<4; (c) duplicate-reaction-date skip rule exposure."""
import sys, json, glob, re
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

D = pd.read_csv(f"{OUT}/t4_tests.csv")
T = pd.DataFrame(json.load(open(RESULTS))["tests"])
assert (D["n_mine"].values == T["n"].values).all()
for mine, th in (("loss_model", "loss_model"), ("loss_base", "loss_base"), ("rel", "rel_improvement"), ("t_mine", "t")):
    eq = np.isclose(np.round(D[mine].values, 6), T[th].values, rtol=0, atol=1.5e-9)
    print(f"round(mine,6) == theirs for {th}: {int(eq.sum())}/{len(T)}; max |mine - theirs| = {np.abs(D[mine].values - T[th].values).max():.2e}")

panel = load_panel(); pop = population_rid(panel)
p1 = pd.concat([pd.read_parquet(p, columns=["rid", "B2_pt"]) for p in glob.glob(f"{FOLDS}/p1_*.parquet") if re.search(r"\d{4}-\d{2}-\d{2}\.parquet$", p)])
x = p1.merge(pop.reset_index()[["rid", "n_prev", "prev_med8"]], on="rid")
print("B2_pt finite <=> n_prev>=4:", bool((x["B2_pt"].notna() == (x["n_prev"] >= 4)).all()), "| rows", len(x), "| B2_pt == prev_med8 where finite: max diff", float((x["B2_pt"] - x["prev_med8"]).abs().max()))

rel = releases()
k = rel[rel["session"].isin(["before_open", "during_market", "after_close"]) & rel["reaction_date"].notna()].drop_duplicates(["symbol", "event_date"])
print("session-known releases:", len(k), "| duplicate (symbol, reaction_date) among them:", int(k.duplicated(["symbol", "reaction_date"]).sum()), "(skip rule exposure)")
print("releases with |ret|>=1.5 or volume==0 in the panel:", int(((panel["ret"].abs() >= 1.5) | (panel["vol_R"] <= 0)).sum()))
