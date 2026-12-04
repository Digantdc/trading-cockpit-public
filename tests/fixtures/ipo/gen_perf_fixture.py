"""Build tests/fixtures/ipo/perf.sample.json — a synthetic ipo_perf.json in the brief §8 shape, from history.sample.json.
Deterministic (seeded); numbers are illustrative. Run: python3 gen_perf_fixture.py <repo>"""
import json, math, random, sys
from datetime import date, timedelta
from statistics import median

ROOT = sys.argv[1]
H = json.load(open(f"{ROOT}/tests/fixtures/ipo/history.sample.json"))
ix = {c: i for i, c in enumerate(H["cols"])}
AS_OF = date(2026, 10, 13)
rnd = random.Random(20261020)
SMALL = {"sme", "gem", "konex"}
BENCH = {"US": ("SP:SPX", "S&P 500"), "IN": ("NSE:CNX500", "Nifty 500"), "HK": ("TVC:HSI", "Hang Seng"), "JP": ("TVC:TOPIX", "TOPIX"),
         "TW": ("TWSE:TAIEX", "TAIEX"), "KR": ("KRX:KOSPI", "KOSPI"), "CN": ("SSE:000300", "CSI 300")}
HZ = [("r1w", 5), ("r1m", 21), ("r3m", 63), ("r6m", 126), ("r1y", 252), ("r18m", 378), ("r2y", 504), ("r3y", 756)]
s4 = lambda v: None if v is None else float(f"{v:.4g}")

# lane A's shipped shape (2026-10-20 16:27): derivable columns (x_since, val_chg, left_usd, peak_ret) left out, inst as 0/1,
# rows trimmed of trailing nulls, plus lockup_ev / lockup_conf / fy_ipo / px_last
cols = ["id", "kind", "inst", "px_status", "d1", "since", "dd_peak", "b_since", "val_ipo_usd", "val_src", "val_now_usd", "lockup", "lockup_src",
        "split_f", "a_since", "days_above", "r1w", "r1m", "r3m", "r6m", "r1y", "x1y", "r18m", "r2y", "r3y", "peak_date", "ps_ipo", "ps_now", "rev_x",
        "rev_fy", "fy_ipo", "quiet", "sec_pct", "lockup_ev", "lockup_conf", "px_last"]
rows, objs = [], []
for i, a in enumerate(H["rows"]):
    g = lambda k: a[ix[k]] if k in ix else None
    ld = date.fromisoformat(str(g("list_date"))[:10])
    age_td = (AS_OF - ld).days * 252 / 365
    spac = g("is_spac") is True
    kind = "spac" if spac else ("fpo" if i % 97 == 13 else "second_listing" if i % 89 == 5 else "direct" if i % 83 == 7 else "ipo")
    deal = g("deal_size_usd")
    mcap = g("mcap_usd")
    board = (g("board") or "").lower()
    since_h = g("since_ret")
    d1 = g("day1_ret")
    has_px = since_h is not None and g("tv_symbol")
    split = 1.0 if i % 11 else (2.0 if i % 2 else 0.1)
    since = None if not has_px else (since_h if split == 1.0 else (1 + since_h) * (1.08 if split > 1 else 0.93) - 1)
    val_ipo = None
    if mcap and since_h is not None and since_h > -0.99:
        val_ipo = mcap / (1 + since_h)
    elif deal:
        val_ipo = deal * 5
    # scope decision 2026-10-20: second listings stay in; direct listings leave
    inst = not (spac or kind in ("fpo", "direct") or board in SMALL) and ((deal or 0) >= 25e6 if deal else (val_ipo or 0) >= 1e8 if val_ipo else True)
    b = rnd.uniform(-0.15, 0.6) * min(1, max(0.05, age_td / 756))
    hz = {}
    for k, n in HZ:
        hz[k] = None if (since is None or age_td < n) else (1 + (d1 or 0)) * (1 + rnd.gauss(0, 0.25) * math.sqrt(n / 252)) - 1
    peak = None if since is None else max(since, d1 or 0, *(v for v in hz.values() if v is not None)) + abs(rnd.gauss(0, 0.2))
    dd = None if since is None else (1 + since) / (1 + peak) - 1
    rev_ok = has_px and i % 3 != 0 and not spac
    ps_ipo = s4(rnd.uniform(1.2, 30)) if rev_ok else None
    rev_x = s4(rnd.uniform(0.6, 3.5)) if rev_ok else None
    val_now = mcap if has_px else None
    ps_now = s4(ps_ipo * (val_now / val_ipo) / rev_x) if rev_ok and val_now and val_ipo else None
    cc = g("cc")
    lock = ld + timedelta(days=180) if cc == "US" else ld + timedelta(days=182)
    o = dict(id=g("id"), kind=kind, inst=bool(inst), split_f=split if has_px else None, d1=s4(d1), **{k: s4(v) for k, v in hz.items()},
             since=s4(since), a_since=s4(None if since is None or d1 is None else (1 + since) / (1 + d1) - 1), b_since=s4(b if has_px else None),
             x_since=s4(None if since is None else (1 + since) / (1 + b) - 1), x1y=s4(None if hz["r1y"] is None else (1 + hz["r1y"]) / (1 + b * 0.6) - 1),
             peak_ret=s4(peak), peak_date=(ld + timedelta(days=int(rnd.uniform(5, max(6, (AS_OF - ld).days))))).isoformat() if peak is not None else None,
             dd_peak=s4(dd), days_above=s4(rnd.uniform(0, 1)) if has_px else None, val_ipo_usd=s4(val_ipo), val_src=("exact" if cc == "US" else "approx") if val_ipo else None,
             val_now_usd=s4(val_now), val_chg=s4(val_now - val_ipo) if val_now and val_ipo else None, ps_ipo=ps_ipo, ps_now=ps_now, rev_x=rev_x,
             rev_fy=str(ld.year - 1) if rev_ok else None, lockup=lock.isoformat(), lockup_src="exact" if cc == "US" else ("rule:low" if cc == "JP" else "rule"),
             quiet=(ld + timedelta(days=40)).isoformat() if cc == "US" else None, sec_pct=s4(rnd.uniform(0, 0.6)) if cc == "US" else None,
             left_usd=s4(deal * d1) if deal and d1 is not None else None, px_status="ok" if has_px else ("no_tv" if not g("tv_symbol") else "pending"))
    o["_cc"], o["_y"], o["_ld"], o["_deal"], o["_sec"] = cc, ld.year, ld, deal, g("sector")
    o["lockup_ev"] = None if cc == "US" else ("Anchor 50% 90d" if cc == "IN" else "Cornerstone 6m + Controlling 6m" if cc == "HK" else "Lock-up 180d (typical)")
    o["lockup_conf"] = None if cc == "US" else ("low" if cc == "JP" else "high")
    o["lockup_src"] = "exact" if cc == "US" else "rule"
    o["fy_ipo"] = ld.year - 1 if rev_ok else None
    o["px_last"] = None
    if i == 7:   # one implausible approx value (a reverse split after dilution) — the UI must leave it out of every sum
        o["val_ipo_usd"], o["val_src"], o["since"] = 1.8e15, "approx", -0.9999
    objs.append(o)
    row = [o[c] if c != "inst" else (1 if o["inst"] else 0) for c in cols]
    while row and row[-1] is None: row.pop()
    rows.append(row)

def q(v, p):
    v = sorted(x for x in v if x is not None)
    if not v: return None
    k = (len(v) - 1) * p; f = math.floor(k); c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)

def cohort(rs):
    sn = [r["since"] for r in rs if r["since"] is not None]
    path = {}
    for key, col in [("0", "d1")] + [(k[1:], k) for k, _ in HZ]:
        v = [r[col] for r in rs if r[col] is not None]
        path[key] = [s4(q(v, .25)), s4(q(v, .5)), s4(q(v, .75)), s4(0.01 * len(key) + 0.02), len(v)]
    g = [r for r in rs if r["rev_x"] is not None and r["ps_now"] is not None]
    return dict(n=len(rs), raised_usd=s4(sum(r["_deal"] or 0 for r in rs)), val_ipo_usd=s4(sum(r["val_ipo_usd"] or 0 for r in rs)),
                val_now_usd=s4(sum(r["val_now_usd"] or 0 for r in rs)), med_d1=s4(q([r["d1"] for r in rs], .5)), med_since=s4(q(sn, .5)),
                med_x=s4(q([r["x_since"] for r in rs], .5)), pct_above=s4(sum(1 for v in sn if v > 0) / len(sn)) if sn else None,
                pct_broken=s4(sum(1 for v in sn if v < 0) / len(sn)) if sn else None, pct_double=s4(sum(1 for v in sn if v >= 1) / len(sn)) if sn else None,
                med_dd_peak=s4(q([r["dd_peak"] for r in rs], .5)), left_usd=s4(sum(r["left_usd"] or 0 for r in rs)), path=path,
                grow=dict(med_rev_x=s4(q([r["rev_x"] for r in g], .5)), med_ps_ipo=s4(q([r["ps_ipo"] for r in g], .5)), med_ps_now=s4(q([r["ps_now"] for r in g], .5)), n=len(g)))

cohorts = {}
mkts = ["ALL"] + sorted(BENCH)
years = ["ALL", "L12M"] + [str(y) for y in range(2021, 2027)]
for m in mkts:
    for y in years:
        for sc in ("inst", "all"):
            rs = [r for r in objs if (m == "ALL" or r["_cc"] == m) and (sc == "all" or r["inst"]) and
                  (y == "ALL" or (y == "L12M" and 0 <= (AS_OF - r["_ld"]).days < 365) or str(r["_y"]) == y)]
            if rs: cohorts[f"{m}|{y}|{sc}"] = cohort(rs)

def weekly(seed):
    rr = random.Random(seed); d = date(2021, 1, 4); out = {"dates": [], "ipo": [], "index": []}; a = b = 100.0
    while d <= AS_OF:
        out["dates"].append(d.isoformat()); out["ipo"].append(round(a, 2)); out["index"].append(round(b, 2))
        a *= 1 + rr.gauss(-0.0015, 0.035); b *= 1 + rr.gauss(0.0016, 0.018); d += timedelta(days=7)
    return out
basket = {m: dict(weekly(k), bench=m, n_members=40 + k) for k, m in enumerate(mkts) if m != "ALL"}
STATES = {"US": "Open", "IN": "Hot", "HK": "Open", "JP": "Selective", "TW": "Selective", "KR": "Shut", "CN": "Open"}
window = {cc: dict(state=STATES[cc], score=round(rnd.uniform(0, 1), 3), pace_x=round(rnd.uniform(0.4, 2.2), 2), n_90d=rnd.randint(3, 60), med_d1_90d=s4(rnd.uniform(-0.05, 0.4)),
                   pct_above_6m=s4(rnd.uniform(0.3, 0.8)), basket_rel_6m=s4(rnd.uniform(-0.2, 0.2)), months=36,
                   reasons=[f"pace {rnd.uniform(0.4, 2.2):.1f}× its 3-year average ({rnd.randint(5, 95)}th pct)", "median day-1 in the top third (71st pct)"]) for cc in sorted(BENCH)}
supply = []
for r in objs:
    ev0 = "Lock-up 180d" if r["_cc"] == "US" else r["lockup_ev"]
    for ev, d, src, conf in ((ev0, date.fromisoformat(r["lockup"]), r["lockup_src"], r["lockup_conf"]),) + ((("Quiet period ends", date.fromisoformat(r["quiet"]), "exact", None),) if r["quiet"] else ()):
        if 0 <= (d - AS_OF).days <= 60:
            it = dict(id=r["id"], event=ev, date=d.isoformat(), src=src)
            if src != "exact": it["conf"] = conf
            if r["_cc"] == "IN": it["pct"] = 50
            supply.append(it)
out = dict(as_of=AS_OF.isoformat(), built_at="2026-10-13T07:30:00+08:00",
           method="SAMPLE FIXTURE — a synthetic ipo_perf.json in the shape of state/briefs/ipo-v3-revamp.md §8 for the render test; values are illustrative.",
           cols=cols, rows=rows, bench=dict({cc: dict(symbol=s, label=l, last=1000.0, asof=AS_OF.isoformat()) for cc, (s, l) in BENCH.items()}, KOSDAQ=dict(symbol="KRX:KOSDAQ", label="KOSDAQ", last=800.0, asof=AS_OF.isoformat())),
           bench_rule=dict({cc: cc for cc in BENCH}, **{"KR:kosdaq": "KOSDAQ"}),
           cohorts=cohorts, basket=basket, window=window, supply=supply, stats=dict(rows=len(rows), priced=sum(1 for o in objs if o["px_status"] == "ok")))
json.dump(out, open(f"{ROOT}/tests/fixtures/ipo/perf.sample.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(len(rows), "rows,", len(cohorts), "cohorts,", len(supply), "supply events")
