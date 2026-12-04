#!/usr/bin/env python3
"""IBD fact-check helper (read-only) for appending forwarded IBD emails. Reads only the requested symbol's bars.

  pc.py bars  SYM START [END]     daily bars START..END (default END = latest) with
                                  %chg, vol multiple vs prior-50d avg, d50/d21e/d10wk/d200,
                                  ATR21%, YTD%, up/down streak, 52wk high
  pc.py highs SYM PRICE [TOL]     sessions whose HIGH is within TOL (default 0.01) of PRICE
                                  in the last 3 years, plus the max high of 2025/2026
  pc.py prior SYM                 earlier IBD entries for SYM (ibd_emails.json) and their
                                  scored rows (web/data/ibd.json)
  pc.py info  SYM                 universe name/sector/industry/earnings_date
"""
import json
import sys

import pandas as pd
import pyarrow.dataset as ds

from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[2])


def load(sym):
    for path in ("data/ohlcv.parquet", "data/ibd_ohlcv.parquet"):
        t = ds.dataset(f"{ROOT}/{path}").to_table(filter=ds.field("symbol") == sym).to_pandas()
        if len(t):
            df = t.sort_values("date").drop_duplicates("date").reset_index(drop=True)
            df["src"] = path.split("/")[-1]
            return df
    sys.exit(f"no bars for {sym} (main parquet or IBD store)")


def enrich(df):
    c = df["close"]
    df["chg"] = c.pct_change() * 100
    df["volx"] = df["volume"] / df["volume"].shift(1).rolling(50).mean()
    df["sma50"] = c.rolling(50).mean()
    df["sma200"] = c.rolling(200).mean()
    df["ema21"] = c.ewm(span=21, adjust=False).mean()
    wk = c.groupby(df["date"].dt.to_period("W-FRI")).transform("last")
    # 10-week line = mean of the last 10 weekly closes (current week counts at today's close)
    wkly = df.groupby(df["date"].dt.to_period("W-FRI"))["close"].last()
    sma10w = wkly.rolling(10).mean()
    df["sma10w"] = df["date"].dt.to_period("W-FRI").map(sma10w)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - c.shift()).abs(),
                    (df["low"] - c.shift()).abs()], axis=1).max(axis=1)
    df["atr21"] = tr.rolling(21).mean() / c * 100
    yr_end = {}
    for y in df["date"].dt.year.unique():
        prev = df[df["date"].dt.year == y - 1]
        if len(prev):
            yr_end[y] = prev["close"].iloc[-1]
    df["ytd"] = [(r.close / yr_end[r.date.year] - 1) * 100 if r.date.year in yr_end else None
                 for r in df.itertuples()]
    s = []
    run = 0
    for x in df["chg"].fillna(0):
        run = (run + 1 if run >= 0 else 1) if x > 0 else ((run - 1 if run <= 0 else -1) if x < 0 else 0)
        s.append(run)
    df["streak"] = s
    df["hi52"] = df["high"].rolling(252, min_periods=20).max()
    _ = wk
    return df


def pctd(a, b):
    return None if pd.isna(a) or pd.isna(b) or not b else (a / b - 1) * 100


def cmd_bars(sym, start, end=None):
    df = enrich(load(sym))
    m = (df["date"] >= start) & ((df["date"] <= end) if end else True)
    print(f"{sym} src={df['src'].iloc[0]} last={df['date'].iloc[-1].date()}  "
          "(d50/d21e/d10w/d200 = close vs line %, volx = vol / prior-50d avg)")
    print(f"{'date':10} {'dow':3} {'open':>9} {'high':>9} {'low':>9} {'close':>9} {'chg%':>6} "
          f"{'volx':>5} {'d50':>6} {'d21e':>6} {'d10w':>6} {'d200':>6} {'atr%':>5} {'ytd%':>7} {'stk':>3} {'hi52':>9}")
    for r in df[m].itertuples():
        f = lambda v, w, p=2: f"{v:>{w}.{p}f}" if v is not None and not pd.isna(v) else " " * (w - 1) + "-"
        print(f"{r.date.date()} {r.date.strftime('%a')} {f(r.open,9)} {f(r.high,9)} {f(r.low,9)} {f(r.close,9)} "
              f"{f(r.chg,6)} {f(r.volx,5)} {f(pctd(r.close,r.sma50),6,1)} {f(pctd(r.close,r.ema21),6,1)} "
              f"{f(pctd(r.close,r.sma10w),6,1)} {f(pctd(r.close,r.sma200),6,1)} {f(r.atr21,5,1)} {f(r.ytd,7,1)} "
              f"{r.streak:>3} {f(r.hi52,9)}")


def cmd_highs(sym, price, tol=0.01):
    df = load(sym)
    price, tol = float(price), float(tol)
    recent = df[df["date"] >= df["date"].iloc[-1] - pd.Timedelta(days=3 * 365)]
    hit = recent[(recent["high"] - price).abs() <= tol + 1e-9]
    print(f"{sym}: sessions with HIGH within {tol} of {price}:")
    for r in hit.itertuples():
        print(f"  {r.date.date()} {r.date.strftime('%a')} high={r.high} close={r.close}")
    if not len(hit):
        near = recent.iloc[(recent["high"] - price).abs().argsort()[:5]]
        print("  none; nearest highs:", ", ".join(f"{r.date.date()} {r.high}" for r in near.itertuples()))
    above = recent[recent["high"] > price + tol]
    if len(above):
        print(f"  last session with high above {price}: {above['date'].iloc[-1].date()} ({above['high'].iloc[-1]})")
    for y in (2025, 2026):
        yy = df[df["date"].dt.year == y]
        if len(yy):
            i = yy["high"].idxmax()
            print(f"  {y} max high {df.loc[i,'high']} on {df.loc[i,'date'].date()}")


def cmd_prior(sym):
    e = json.load(open(f"{ROOT}/data/ibd_emails.json"))
    rows = {(r["symbol"], r["email_date"], r["section"]): r for r in json.load(open(f"{ROOT}/web/data/ibd.json"))["rows"]}
    hits = [x for x in e["entries"] if x["symbol"] == sym]
    if not hits:
        print(f"No prior IBD row for {sym}.")
    for x in hits:
        r = rows.get((sym, x["email_date"], x["section"]), {})
        print(f"{x['email_date']} {x['section']:10} state={x['state']} bp={x.get('buy_point')} "
              f"entry {r.get('entry_date')} @ {r.get('entry_close')} ret_now={r.get('ret_now')} "
              f"verdict={r.get('verdict')} last={r.get('last_date')}")


def cmd_info(sym):
    sys.path.insert(0, f"{ROOT}/pipeline")
    import common
    u = common.load_universe()
    print(u.loc[sym].to_dict() if sym in u.index else f"{sym} NOT in universe")


if __name__ == "__main__":
    a = sys.argv[1:]
    {"bars": cmd_bars, "highs": cmd_highs, "prior": cmd_prior, "info": cmd_info}[a[0]](*a[1:])
