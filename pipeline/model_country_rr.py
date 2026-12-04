#!/usr/bin/env python3
"""M-028 country relative-return ranker — thin runner. Model code and the validation record live in models/M-028/.

  python3 pipeline/model_country_rr.py --score   # monthly/nightly (< 30 s): ranking at the latest month-end
  python3 pipeline/model_country_rr.py --check   # validate whichever output exists against the contract

v1 verdict (models/M-028/artifacts/adopted.json): NOT FIT — nothing beat 12-1 momentum of the composites and
momentum itself failed the display bar. While the verdict is below FIT WITH CONDITIONS this runner NEVER writes
web/data/country_rr.json: it writes the shadow ranking to models/M-028/forward/country_rr_shadow.json and upserts
one ledger row per market and month-end into models/M-028/forward/ledger.csv (forward tracking for a v2 decision).
If a later verdict sets display=true with rating FIT / FIT WITH CONDITIONS, the same payload goes to
web/data/country_rr.json instead, unless the kill switch models/M-028/SUSPENDED exists.

Reads the M-028 deep pull plus the live stores (TradingView bars only), no network, no IBKR, nothing billed.
--score never raises: on an error it records status 'failed' in the shadow file and exits 0.
status: 'ok' | 'stale' (newest US session > 5 weekdays before the run date, or a market missing at the month-end)
| 'suspended' | 'failed'.
Where a displayed ranking would surface (no edits made): the Macro 🌐 Countries board (web/app.js:8162 face list,
data via country_macro.json at :8134) and the Macro verdict strip (web/app.js:8673, built by
pipeline/fetch_country_macro.py:773 build_verdicts).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
M028 = ROOT / "models" / "M-028"
CODE = M028 / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

import panel as PN  # noqa: E402
import universe as U  # noqa: E402

WEB_OUT = ROOT / "web" / "data" / "country_rr.json"
FWD = M028 / "forward"
SHADOW_OUT = FWD / "country_rr_shadow.json"
LEDGER = FWD / "ledger.csv"
ADOPTED = M028 / "artifacts" / "adopted.json"
SUSPENDED = M028 / "SUSPENDED"
DISPLAY_RATINGS = {"FIT", "FIT WITH CONDITIONS"}
COMP_FEATURES = ("mom12_1", "carry", "real", "slope", "tot")
LABEL = {"mom12_1": "12-1 momentum", "mom6_1": "6-1 momentum", "carry": "2Y carry vs US", "real": "real policy rate",
         "slope": "curve 10Y-2Y", "tot": "terms-of-trade 6m"}


def _atomic_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str, allow_nan=False))
    os.replace(tmp, path)


def _atomic_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _num(x, nd=5):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def load_contract() -> dict:
    try:
        return json.loads(ADOPTED.read_text())
    except Exception:
        return {"rating": "NOT FIT", "display": False, "rule": "B1", "horizon": None, "shadow_rule": "B1",
                "shadow_horizon": 63, "headline": "no adopted.json — treated as NOT FIT"}


def rule_scores(p: pd.DataFrame, contract: dict) -> pd.DataFrame:
    """Every pre-registered rule's score on the panel (same definitions as code/evaluate.py)."""
    for f in PN.FEATURES:
        p[f"z_{f}"] = PN.zscore(p, f)
    p["B1"] = p["mom12_1"].where(p["in_pop"])
    p["B2"] = p["z_carry"]
    p["V1"] = p["z_mom12_1"] + p["z_carry"]
    p["V2"] = p["V1"] + p["z_real"] + p["z_slope"]
    p["V3"] = p["V2"] + p["z_tot"]
    p["V5"] = p["z_mom6_1"] + p["z_carry"]
    for h, fit in (contract.get("v4_latest_fit") or {}).items():
        beta = (fit or {}).get("beta")
        if beta:
            cols = list(beta)
            p[f"V4_{h}"] = (p[cols].fillna(0.0).values @ np.array([beta[c] for c in cols])).astype(float)
            p.loc[~p["in_pop"], f"V4_{h}"] = np.nan
    return p


def components(row: pd.Series, rule: str) -> list:
    """Top 3 terms by |z|: the rule's own terms for a composite rule, the V3 feature z-scores as context for B1."""
    terms = {"V1": ("mom12_1", "carry"), "V2": ("mom12_1", "carry", "real", "slope"),
             "V3": COMP_FEATURES, "V5": ("mom6_1", "carry"), "B2": ("carry",)}.get(rule, COMP_FEATURES)
    out = [{"feature": f, "label": LABEL[f], "z": _num(row.get(f"z_{f}"), 3), "value": _num(row.get(f), 4)}
           for f in terms if np.isfinite(row.get(f"z_{f}", np.nan))]
    return sorted(out, key=lambda c: -abs(c["z"] or 0.0))[:3]


RULE_COLS = ("B1", "B2", "V1", "V2", "V3", "V5", "V4_63", "V4_126")


def scoreboard(p: pd.DataFrame, ledger_path: Path) -> dict:
    """Forward record: per-date Spearman IC of the scores AS ISSUED (ledger) vs matured y; never refit."""
    if not ledger_path.exists():
        return {"n_issued_dates": 0, "note": "no forecast issued yet"}
    L = pd.read_csv(ledger_path)
    L["as_of"] = pd.to_datetime(L["as_of"])
    out = {"n_issued_dates": int(L["as_of"].nunique()), "first_issue": str(L["as_of"].min().date())}
    for h in PN.HORIZONS:
        m = L.merge(p[["date", "market", f"y{h}"]], left_on=["as_of", "market"], right_on=["date", "market"])
        m = m[np.isfinite(m[f"y{h}"])]
        res = {}
        for r in RULE_COLS:
            if r not in m.columns:
                continue
            ics = []
            for _, g in m.groupby("as_of"):
                ok = np.isfinite(g[r].values)
                if ok.sum() >= 15:
                    ics.append(pd.Series(g[r].values[ok]).rank().corr(pd.Series(g[f"y{h}"].values[ok]).rank()))
            if ics:
                res[r] = {"mean_ic": round(float(np.mean(ics)), 4), "n_dates": len(ics)}
        out[f"h{h}"] = res or {"note": f"no {h}-session forecast has matured yet"}
    return out


def build_payload(S: dict, contract: dict, run_date: dt.date) -> tuple[dict, pd.DataFrame]:
    panel, meta = PN.build_panel(S, live_tail=True)
    p = rule_scores(panel, contract)
    t = p.loc[p["in_pop"], "date"].max()
    cur = p[(p["date"] == t) & p["in_pop"]].copy()
    display = bool(contract.get("display")) and contract.get("rating") in DISPLAY_RATINGS
    rule = contract.get("rule") if display else contract.get("shadow_rule", "B1")
    horizon = contract.get("horizon") if display else contract.get("shadow_horizon", 63)
    col = f"V4_{horizon}" if rule == "V4" else rule
    cur = cur.sort_values([col, "market"], ascending=[False, True]).reset_index(drop=True)
    cur["rank"] = np.arange(1, len(cur) + 1)
    sessions = PN.us_sessions(S)
    latest = sessions[-1]
    behind = int(np.busday_count(latest.date(), run_date))
    missing = sorted(set(U.MARKET_NAMES) - set(cur["market"]))
    status = "ok" if behind <= 5 and not missing else "stale"
    rows = []
    for _, r in cur.iterrows():
        rows.append({"market": r["market"], "rank": int(r["rank"]), "score": _num(r[col], 5),
                     "components": components(r, rule), "etf": U.ETF.get(r["market"]),
                     "composite": meta["composites"][r["market"]]["symbol"],
                     "scores": {k: _num(r[k], 4) for k in RULE_COLS if k in r.index}})
    tails = {mk: {"tail_idx": c["tail_idx"], "tail_fx": c["tail_fx"], "last": c["last"]}
             for mk, c in meta["composites"].items() if c.get("tail_idx") or c.get("tail_fx")}
    payload = {
        "schema": "country_rr/1", "model": "M-028", "version": contract.get("version", "v1"),
        "as_of": str(pd.Timestamp(t).date()), "horizon": horizon, "rule": rule,
        "rating": contract.get("rating"), "display": display,
        "status": "suspended" if (display and SUSPENDED.exists()) else status,
        "headline": contract.get("headline"),
        "note": ("Rank of each market's expected USD return minus the cap-weighted world over the next "
                 f"{horizon} US sessions; rank-valid only, never a level or a size. ") + (
            "" if display else "SHADOW: v1 is NOT FIT (nothing beat 12-1 momentum, which itself has no out-of-sample "
                               "edge 2014-2023); kept for forward tracking only, not for display."),
        "latest_session": str(latest.date()), "weekdays_behind": behind, "missing_markets": missing,
        "live_tails": tails, "scoreboard": scoreboard(p, LEDGER), "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "rows": rows,
    }
    led = cur[["date", "market", "P"] + list(PN.FEATURES) +
              [c for c in RULE_COLS if c in cur.columns] + ["rank"]].copy()
    led["date"] = led["date"].dt.date.astype(str)
    led = led.rename(columns={"date": "as_of", "rank": f"rank_{rule}"})
    return payload, led


def upsert_ledger(led: pd.DataFrame) -> int:
    old = pd.read_csv(LEDGER) if LEDGER.exists() else None
    if old is not None:
        old = old[old["as_of"].astype(str) != str(led["as_of"].iloc[0])]
    new = led if old is None or old.empty else pd.concat([old, led], ignore_index=True)
    new = new.sort_values(["as_of", "market"])
    _atomic_csv(LEDGER, new)
    return int(len(new))


def score(run_date: dt.date | None = None) -> int:
    t0 = time.time()
    run_date = run_date or dt.date.today()
    contract = load_contract()
    try:
        S = PN.series_map(PN.load_long())
        payload, led = build_payload(S, contract, run_date)
        target = WEB_OUT if payload["display"] and payload["status"] != "suspended" else SHADOW_OUT
        payload["elapsed_s"] = round(time.time() - t0, 2)
        _atomic_json(target, payload)
        n = upsert_ledger(led)
        if target == SHADOW_OUT and WEB_OUT.exists():
            print(f"WARNING: {_rel(WEB_OUT)} exists although M-028 is {payload['rating']}; "
                  "it was not written by this run — remove it by hand if it should not ship.")
        print(f"model_country_rr --score: {payload['status']} as_of {payload['as_of']} rule {payload['rule']} "
              f"h={payload['horizon']} -> {_rel(target)} (ledger {n} rows) in {payload['elapsed_s']} s")
        return 0
    except Exception as e:  # never raise from --score
        err = f"{type(e).__name__}: {e}"
        try:
            last = json.loads(SHADOW_OUT.read_text()) if SHADOW_OUT.exists() else {"rows": []}
        except Exception:
            last = {"rows": []}
        last.update({"status": "failed", "error": err, "trace": traceback.format_exc()[-1500:],
                     "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
        try:
            _atomic_json(SHADOW_OUT, last)
        except Exception:
            pass
        print(f"ERROR model_country_rr --score: {err}", file=sys.stderr)
        return 0


def check_payload(obj: dict) -> list:
    errs = []
    for k in ("as_of", "horizon", "rows", "rating", "status", "rule"):
        if k not in obj:
            errs.append(f"missing key {k}")
    rows = obj.get("rows") or []
    if obj.get("status") != "failed":
        if not rows:
            errs.append("no rows")
        ranks = sorted(r.get("rank") for r in rows)
        if ranks != list(range(1, len(rows) + 1)):
            errs.append("ranks are not 1..n")
        for r in rows:
            for k in ("market", "rank", "score", "components", "etf"):
                if k not in r:
                    errs.append(f"{r.get('market')}: missing {k}")
            if len(r.get("components") or []) > 3:
                errs.append(f"{r.get('market')}: more than 3 components")
        if len({r.get("market") for r in rows}) != len(rows):
            errs.append("duplicate markets")
    if obj.get("display") and obj.get("rating") not in DISPLAY_RATINGS:
        errs.append("display=true with a rating below FIT WITH CONDITIONS")
    return errs


def check() -> int:
    bad = 0
    for path in (WEB_OUT, SHADOW_OUT):
        if not path.exists():
            continue
        obj = json.loads(path.read_text())
        errs = check_payload(obj)
        if path == WEB_OUT and obj.get("rating") not in DISPLAY_RATINGS:
            errs.append("web/data/country_rr.json written for a model below FIT WITH CONDITIONS")
        print(f"{_rel(path)}: " + ("OK" if not errs else "; ".join(errs)))
        bad += bool(errs)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--score", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    return score() if a.score else check()


if __name__ == "__main__":
    sys.exit(main())
