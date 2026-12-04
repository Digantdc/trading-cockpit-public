"""T2 - prev_med8 history feature recomputed from the raw ledger + bars for 30 random population rows with n_prev >= 4."""
import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *


def symbol_events(rel_s, cl, vol, spy, seen_before_validity=False):
    """Valid, de-duplicated release list for one symbol, in event_date order.
    valid = session known, reaction_date has bars on R and on the SPY session before R, |ret| < 1.5, vol(R) > 0.
    A second release mapping to an already-seen reaction_date is skipped."""
    r = rel_s.sort_values("event_date", kind="stable").drop_duplicates(["event_date"], keep="first")
    r = r[r["session"].isin(["before_open", "during_market", "after_close"]) & r["reaction_date"].notna()]
    out, seen = [], set()
    for e, Rt in zip(r["event_date"].values, r["reaction_date"].values):
        R = int(dn(Rt)); i = int(np.searchsorted(spy, R))
        valid, mv = False, np.nan
        if 0 < i < len(spy) and spy[i] == R:
            P = int(spy[i - 1])
            if R in cl and P in cl and vol[R] > 0:
                ret = cl[R] / cl[P] - 1
                if abs(ret) < 1.5:
                    valid, mv = True, abs(ret) * 100
        if seen_before_validity:
            if R in seen:
                continue
            seen.add(R)
            if not valid:
                continue
        else:
            if not valid:
                continue
            if R in seen:
                continue
            seen.add(R)
        out.append((e, R, mv))
    return out


def prev_feature(events, e_row):
    prev = [m for (e, R, m) in events if e < e_row]
    last8 = prev[-8:]
    return (float(np.median(last8)) if last8 else np.nan), len(last8)


if __name__ == "__main__":
    panel = load_panel()
    pop = panel[panel["in_pop"]].reset_index(drop=True)
    cand = pop[pop["n_prev"] >= 4].reset_index(drop=True)
    rng = np.random.RandomState(7)
    S = cand.iloc[rng.choice(len(cand), 30, replace=False)].copy()
    spy = spy_dates()
    rel = releases()
    rel = rel[rel["symbol"].isin(S["symbol"].unique())]
    bars = read_bars(S["symbol"].unique())
    cls = {s: dict(zip(g["dn"].values, g["close"].values)) for s, g in bars.groupby("symbol")}
    vols = {s: dict(zip(g["dn"].values, g["volume"].values)) for s, g in bars.groupby("symbol")}
    rows = []
    for _, r in S.iterrows():
        s = r["symbol"]
        rs = rel[rel["symbol"] == s]
        ev1 = symbol_events(rs, cls[s], vols[s], spy, False)
        ev2 = symbol_events(rs, cls[s], vols[s], spy, True)
        m1, n1 = prev_feature(ev1, r["event_date"].to_datetime64())
        m2, n2 = prev_feature(ev2, r["event_date"].to_datetime64())
        # how many releases of this symbol before the row were dropped/skipped (edge-case exposure)
        nrel_prev = int((rs["event_date"] < r["event_date"]).sum())
        rows.append(dict(symbol=s, event_date=r["event_date"], reaction_date=r["reaction_date"], n_prev_theirs=int(r["n_prev"]), n_prev_mine=n1,
                         prev_med8_theirs=r["prev_med8"], prev_med8_mine=m1, prev_med8_variant2=m2, n_variant2=n2, n_ledger_releases_before=nrel_prev))
    D = pd.DataFrame(rows)
    D["diff"] = (D["prev_med8_mine"] - D["prev_med8_theirs"]).abs()
    D["diff_v2"] = (D["prev_med8_variant2"] - D["prev_med8_theirs"]).abs()
    print(D[["symbol", "event_date", "n_prev_theirs", "n_prev_mine", "prev_med8_theirs", "prev_med8_mine", "diff", "diff_v2"]].to_string())
    mx = float(D["diff"].max()); nmis = int((D["n_prev_theirs"] != D["n_prev_mine"]).sum())
    print("max abs diff", mx, "| n mismatches >=1e-6:", int((D["diff"] >= 1e-6).sum()), "| NaN:", int(D["diff"].isna().sum()), "| n_prev mismatches:", nmis,
          "| variant2 max diff:", float(D["diff_v2"].max()))
    passed = mx < 1e-6 and nmis == 0 and D["diff"].notna().all()
    print("T2", "PASS" if passed else "FAIL")
    D.to_csv(f"{OUT}/t2_rows.csv", index=False)
    json.dump(dict(n=len(D), max_abs_diff=mx, n_prev_mismatches=nmis, passed=bool(passed), variant2_max=float(D["diff_v2"].max())), open(f"{OUT}/t2_result.json", "w"), indent=1)
