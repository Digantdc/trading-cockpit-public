#!/usr/bin/env python3
"""fetch_crypto.py -> web/data/crypto.json -- deduplicated top-coin crypto board.

Wave 5 (ROADMAP_2026H2.md Sec.7 + Appendix A). Built from the anonymous TradingView
`crypto/scan` endpoint (same request shape as fetch_intl_universe.py::scan, retried
through common.fetch_with_retry -- see tv-data-access-quirks memory for why: TV
throttles anonymous callers with an HTTP 200 + empty data array, never an error
status, so a short reply must be RETRIED, not accepted as a real empty market).

THE CENTRAL PROBLEM: crypto/scan has NO aggregated "CRYPTO:BTC" symbol -- every
row is one (exchange, pair) listing, so Bitcoin alone shows up as BINANCE:BTCUSDT,
COINBASE:BTCUSD, KRAKEN:BTCUSD, BITSTAMP:BTCUSD, ... (62,968 rows total, Appendix
A). This file's job is turning that into ONE row per coin.

DEDUPE KEY, and a bug found and fixed while building this (2026-09-04): the
obvious approach -- strip a quote-currency suffix (USDT/USDC/USD/...) off the
`name` field -- FRAGMENTS the top coins instead of merging them, because a few
exchanges use non-standard base tickers for the same asset (Bitfinex's Tether
pair is named "USTUSD", not "USDTUSD" or "TETHERUSD"). Probed live: stripping
`name` split Tether's ~$183B cap across THREE buckets ("USD", "US", "USDT"),
and did the same to BNB ("BN" / "BNB") and USDC ("USDC" / "UDC"). The scanner's
`base_currency_desc` column ("Bitcoin", "Tether USDt", "BNB", ...) is TradingView's
own normalized name for the base asset and is consistent across every exchange's
listing of it, so THAT is the dedupe key, not the per-exchange ticker. `symbol`
(BTC, ETH, ...) is derived separately, by stripping the quote suffix off just the
ONE reference row kept for that coin (below) -- reference rows are chosen by
liquidity and are therefore almost always a standard-naming venue (Coinbase,
Kraken, Binance, OKX), so the derived symbol is clean in practice.

REFERENCE ROW PER COIN: TradingView computes `market_cap_calc` (price x supply)
ONLY on rows quoted in `currency=="USD"` -- confirmed live: BINANCE:BTCUSDT (a
real, high-volume spot pair) reports `market_cap_calc: None`, because it is
quoted in USDT, not USD. So every field this file trusts (cap, price used for
ranking, dedupe) comes from the USD-fiat-pair side of a coin's market, which is
almost always thinner than its USDT-quoted trading on Binance/OKX/Bybit -- those
pairs simply cannot be tied to a cap-verified coin identity through this endpoint.
This is why "dollar volume" here is a WEAKER liquidity signal than a real 24h
consolidated figure and is used only as a dead-feed floor (below), never as the
board's primary ranking -- Appendix A is explicit that market_cap_calc is the
sort key, "never the dead volume field, or you surface DEX long-tail noise."

Two more filters do the noise-surfacing work Appendix A warns about, and were
found by probing rather than assumed: `type=="spot"` and `market_cap_calc > 0`
together drop every perpetual-future row (BTCUSD.P, BTCUSDT.P -- these carry
`market_cap_calc: None` and, on at least one venue, a `volume` field that is not
even denominated in the underlying, producing a nonsense "$51 trillion" dollar
volume if close*volume were taken at face value) and every DEX/AMM pool row
(Uniswap/PancakeSwap/Raydium micro-priced tokens with `market_cap_calc: None`
and volume in the quintillions) -- both classes vanish once market_cap_calc must
be a real positive number, without needing an exchange denylist.

ALWAYS-NULL FIELDS (Appendix A, confirmed live 2026-09-04): `24h_vol_cmc`,
`circulating_supply`, `volatility.D`. Not requested here -- there is nothing to
carry. `close * volume` on the reference row stands in for the dead volume
field, per Appendix A's own instruction.

MOMENTUM COLUMNS: Perf.W / Perf.1M / Perf.3M / Perf.6M / Perf.YTD were checked
live before use (task instruction) -- all five return real, non-null values
across the top 150 deduped coins (0 nulls). Perf.Y (one year) was ALSO checked
and dropped: on a thin/short-history exchange listing (Bybit's BTCUSD, for
example) it came back numerically identical to Perf.YTD, which means TradingView
is backfilling or clipping it rather than reporting a genuine 1Y change on that
particular listing. Not requested elsewhere in the schema.

COMPOSITE (R6 fix, 2026-09-25 -- macro_insights/AUDIT_crypto.md D3/D4/D6/D7):
`composite` is the cap-weighted mean of each %-change column over the board's
coins EXCLUDING stablecoins, gold-backed tokens, wrapped/staked duplicates and
tokenized stocks (explicit lists below: EXCLUDE_*). Before this fix it averaged
all 150 board rows, so ~10% of its weight was stablecoins reading ~0% and wrapped
BTC/ETH double-counted their underlying (1W +10.7% vs +11.9% ex those). The old
all-board number survives as `composite_all` for traceability. A cap-weighted
composite is still ~65% Bitcoin, so `breadth` adds what it cannot show: the
MEDIAN coin's change and the share of coins UP over 1D/1W/1M (plus the share
beating BTC), computed on the same ex-stable/ex-wrapped set. "% above own 200-day"
is NOT computed -- it needs per-coin history this pipeline does not hold.
Still NOT a reconstructed index level (that needs per-coin daily history).

DOMINANCE: `btc_dominance_pct` is now TradingView's own CRYPTOCAP:BTC.D (the
"TradingView top-125 dominance" the owner sees on a TV chart), read from the
global scanner, with its 1W/1M change in points. The old board-derived figure
(BTC cap / every deduped coin in the fetched universe, incl. stablecoins and
wrapped copies) ran ~1.3 pt low and jumped whenever the scanner's universe
grew (849 -> 950 coins on 09-16); it is kept as `btc_dominance_board_pct` and is
the fallback, labelled as such, only if the CRYPTOCAP read fails.

DATING: `as_of` is the UTC calendar date of the fetch -- the day the scanner's
`change` (1D) measures, from the prior UTC 00:00 daily close -- and
`fetched_at_utc` plus `chg_1d_window_hours` say how much of that UTC day the 1D
figure covers (the 06:15 SGT run covers ~22 h). Before, as_of was the SGT date,
one day ahead of the window it described.

ARCHIVE: every run upserts one row per UTC day into data/crypto_breadth.parquet
(composite ex-stable, median, breadth, dominance, n) so the face gets a memory;
the cross-section has no history source, so the archive starts 2026-09-25.

LIQUIDITY FLOOR: deliberately low ($1,000 reference-row 24h dollar volume, not a
"real" liquidity bar). Reasoning found empirically: even among the top 150 coins
BY CAP, most reference rows show quite low volume (the whole USD-fiat-pair-only
constraint above), so a floor sized like the platform's other liquidity gates
(equities $10-50M/day, Singapore $150M cap) would gut the board -- $100k alone
cuts it from 150 to 63. $1,000 is sized only to drop genuinely dead/zero-ish
feeds (observed: a handful of listings under $100 of session volume) while
keeping legitimate large-cap coins whose USD-fiat pair is simply thin because
their real trading is on a USDT pair this endpoint cannot cap-verify.

Outputs web/data/crypto.json: {as_of, fetched_at_utc, method, rows, composite,
composite_all, breadth, dominance, btc_dominance_pct, ...} and appends
data/crypto_breadth.parquet.
Never overwrites a good file with a bad one -- see guarded_write_json() below,
same instinct as common.guarded_to_parquet but for a row-count-bearing JSON file
(that guard lives in common.py, which this lane may not edit).
"""
import argparse
import datetime as dt
import json
import re
import ssl
import statistics
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

UA = "Mozilla/5.0"
OUT_JSON = config.WEB_DATA_DIR / "crypto.json"
ARCHIVE = Path(__file__).resolve().parent.parent / "data" / "crypto_breadth.parquet"

# ---- R6 exclusion lists (keyed on base_currency_desc, the dedupe key) ---------
# Built from the live universe 2026-09-25 (935 deduped coins). Names that are not
# in today's universe are kept defensively so a coin entering the board later is
# already classified. A new peg that is NOT listed is caught by peg_suspects()
# (WARN in the log + `peg_suspects` in the feed) -- add it here when that fires.
EXCLUDE_STABLE = {
    "Tether USDt", "USDC", "USDS", "Ethena USDe", "Dai",
    "World Liberty Financial USD", "Global Dollar", "PayPal USD", "Ripple USD",
    "USDD", "United Stables", "USDGO", "EURC", "AUSD", "USAT", "Cash",
    "Fidelity Digital Dollar", "Pax Dollar", "Stable Mint United States Dollar",
    "Quantoz USDQ", "U.S. Dollar Payment Token", "EUROP", "Aussie Dollar Token",
    "Open USD",   # OUSD; peg_suspects fired 2026-10-03 (0.9999, -0.01% 1D/1W/1M, $0.67B cap)
    # defensive (not in the 2026-09-25 universe)
    "First Digital USD", "TrueUSD", "Gemini Dollar", "GHO", "crvUSD", "Frax USD",
    "Binance USD", "Falcon USD", "Ethena Staked USDe", "Usual USD", "USDB",
    "Euro Coin", "STASIS EURO", "Agora Dollar", "Resolv USD", "Sky Dollar",
    "BlackRock USD Institutional Digital Liquidity Fund",
}
EXCLUDE_GOLD = {"Tether Gold", "PAX Gold"}          # gold-backed tokens: a gold price, not crypto risk
EXCLUDE_WRAPPED = {
    "Wrapped Bitcoin", "Jito Staked SOL", "Liquid Staked ETH", "Mantle Staked Ether",
    "Coinbase Wrapped Staked ETH", "Marinade Staked SOL", "Mantle Restaked Ether",
    "Crypto.com Staked ETH", "Wrapped Ronin", "Liquid CRO",
    # defensive (not in the 2026-09-25 universe)
    "Lido Staked Ether", "Wrapped stETH", "Rocket Pool ETH", "Wrapped eETH",
    "Coinbase Wrapped BTC", "Binance Staked SOL", "Wrapped Ether", "Wrapped BNB",
    "Jupiter Staked SOL", "Wrapped SOL", "Wrapped Beacon ETH", "Renzo Restaked ETH",
    "Kelp DAO Restaked ETH", "Lombard Staked BTC", "Solv Protocol BTC", "Wrapped TRON",
    "Wrapped AVAX", "Wrapped HYPE", "Staked HYPE",
}
# tokenized equities/ETFs ("MicroStrategy tokenized stock (xStock)", ~100 names):
# a stock price wrapped in a token, not crypto risk appetite. Pattern, because
# the issuer lists a new one most weeks; every match is named in the feed.
TOKENIZED_RE = re.compile(r"tokeni[sz]ed\s*(stock|etf)|\(xstock\)", re.I)

CRYPTOCAP = {"btc_d": "CRYPTOCAP:BTC.D", "usdt_d": "CRYPTOCAP:USDT.D",
             "total": "CRYPTOCAP:TOTAL"}
DOM_LABEL = "TradingView top-125 dominance (CRYPTOCAP:BTC.D)"

COLS = ["name", "base_currency_desc", "exchange", "close", "volume",
        "market_cap_calc", "change", "currency", "type",
        "Perf.W", "Perf.1M", "Perf.3M", "Perf.6M", "Perf.YTD"]

FILTERS = [
    {"left": "currency", "operation": "equal", "right": "USD"},
    {"left": "market_cap_calc", "operation": "greater", "right": 0},
    {"left": "type", "operation": "equal", "right": "spot"},
]

FETCH_RANGE = (0, 3000)     # covers the whole currency==USD & cap>0 universe today
                            # (~2,270 rows, 2026-09-04); wide margin over the ~800
                            # rows measured needed to surface 150 unique coins
MIN_ROWS = 500              # throttle-guard floor for THIS filtered call, not the
                            # full 62,968-row market (see ThrottledScan below)

TOP_N_DEFAULT = 150
LIQ_FLOOR_DEFAULT = 1000.0  # USD, reference-row close*volume -- see module docstring
COMPOSITE_N = 150           # constituents for the cap-weighted composite


class ThrottledScan(RuntimeError):
    """A scan came back with fewer rows than expected. TradingView's anonymous
    throttle replies HTTP 200 with an EMPTY data array -- never an error status
    (reproduced 2026-08-21, see fetch_intl_universe.py and the tv-data-access-
    quirks memory) -- so this must be retried, not accepted as a real result."""


def _is_transient(exc):
    return common._transient_fetch_error(exc) or isinstance(exc, ThrottledScan)


def scan(market, columns, filters, rng, sort_by, sort_order="desc", min_rows=0, label=""):
    """One scanner call. Same request shape as fetch_intl_universe.py::scan
    (columns/filter/range/sort body, UA header, certifi SSL context); retries go
    through common.fetch_with_retry instead of a hand-rolled loop, per the lane
    brief. Returns a list of {col: value, ..., tv: "EXCHANGE:CODE"} dicts."""
    def _once():
        body = json.dumps({"columns": columns, "filter": filters,
                            "range": list(rng),
                            "sort": {"sortBy": sort_by, "sortOrder": sort_order}}).encode()
        req = urllib.request.Request(
            f"https://scanner.tradingview.com/{market}/scan", data=body,
            headers={"Content-Type": "application/json", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=45, context=CTX) as r:
            payload = json.load(r)
        data = payload.get("data", [])
        if len(data) < min_rows:
            raise ThrottledScan(
                f"{market}/scan: {len(data)} rows (expected >= {min_rows}) -- "
                "looks throttled, not a real empty result")
        return data
    data = common.fetch_with_retry(_once, label=label or f"{market} scan",
                                    is_transient=_is_transient)
    return [dict(zip(columns, d["d"]), tv=d["s"]) for d in data]


def strip_quote(name):
    """The quote suffix to strip is always exactly 'USD' -- FILTERS above already
    pins currency=="USD", so every row reaching this function genuinely ends in
    the fiat quote USD (TradingView does NOT normalize USDT/BUSD/... pairs into
    currency=="USD"; BINANCE:BTCUSDT reports currency=="USDT", verified live).

    A multi-suffix list (try USDT/USDC/BUSD/TUSD/... longest-first) was the first
    attempt and is WRONG: several real stablecoin tickers -- BUSD, TUSD, GUSD,
    FDUSD, PYUSD, RLUSD -- themselves END in the letters "USD", so matching them
    against a name that ends in fiat USD spuriously eats one extra character off
    any base ticker whose own last letter is B/T/G/etc. Found live, 2026-09-04:
    BNBUSD stripped to "BN" (not BNB), DOTUSD to "DO" (not DOT), ARBUSD to "AR"
    (not ARB), VETUSD to "VE" (not VET), QNTUSD to "QN" (not QNT), and Tether's
    own USDTUSD to "USD" (not USDT) -- 41 of the top 250 coins by cap came out
    wrong. Since a pair genuinely quoted IN busd/tusd/gusd would carry
    currency=="BUSD"/"TUSD"/"GUSD" (not "USD") and never reach this function,
    there is no real ambiguity to resolve -- stripping exactly the trailing
    "USD" is correct for every row this function sees, not a heuristic guess."""
    name = (name or "").strip()
    if name.endswith("USD") and len(name) > 3:
        return name[:-3]
    return name


def price_round(x):
    if x is None:
        return None
    ax = abs(x)
    nd = 6 if ax < 1 else (4 if ax < 100 else 2)
    return common.rnd(x, nd)


def build_coins(rows):
    """Group per-exchange listings by base_currency_desc (see module docstring for
    why not the ticker), keep the highest-dollar-volume row as each coin's
    reference listing, and shape one board row per coin."""
    groups = {}
    dropped_no_desc = 0
    for r in rows:
        key = r.get("base_currency_desc")
        if not key:
            key = strip_quote(r.get("name"))   # defensive fallback, not expected to fire
            dropped_no_desc += 1
        groups.setdefault(key, []).append(r)
    if dropped_no_desc:
        print(f"  WARN: {dropped_no_desc} rows had no base_currency_desc -- "
              "fell back to name-stripping for those only")

    coins = []
    for coin, grp in groups.items():
        ref = max(grp, key=lambda r: (r.get("close") or 0) * (r.get("volume") or 0))
        dv = (ref.get("close") or 0) * (ref.get("volume") or 0)
        coins.append({
            "coin": coin,
            "symbol": strip_quote(ref.get("name")),
            "price": price_round(ref.get("close")),
            "cap_usd": common.rnd(ref.get("market_cap_calc"), 0),
            "vol_usd": common.rnd(dv, 0),
            "chg_1d": common.rnd(ref.get("change"), 2),
            "chg_1w": common.rnd(ref.get("Perf.W"), 2),
            "chg_1m": common.rnd(ref.get("Perf.1M"), 2),
            "chg_3m": common.rnd(ref.get("Perf.3M"), 2),
            "chg_6m": common.rnd(ref.get("Perf.6M"), 2),
            "chg_ytd": common.rnd(ref.get("Perf.YTD"), 2),
            "ref_exchange": ref.get("exchange"),
            "n_listings": len(grp),
        })
    return coins


def wavg(pairs):
    """Cap-weighted mean of (value, weight) pairs, None if nothing usable --
    same primitive build_home.py's world-board composite uses (wt_1w/wt_1m/...),
    reimplemented locally rather than importing a script this lane does not own."""
    num_, den = 0.0, 0.0
    for v, w in pairs:
        if v is None or w is None or w <= 0:
            continue
        num_ += v * w
        den += w
    return round(num_ / den, 3) if den > 0 else None


def coin_kind(coin):
    """R6 classification of a deduped coin (base_currency_desc)."""
    if coin in EXCLUDE_STABLE:
        return "stablecoin"
    if coin in EXCLUDE_GOLD:
        return "gold-backed"
    if coin in EXCLUDE_WRAPPED:
        return "wrapped/staked"
    if TOKENIZED_RE.search(coin or ""):
        return "tokenized-stock"
    return "coin"


def peg_suspects(coins, min_cap=50e6):
    """Unlisted coins that trade like a $1 peg (0.97-1.03, |1W|<0.6%, |1M|<1%) --
    the stablecoin list above is explicit, so this only WARNS, never excludes."""
    out = []
    for c in coins:
        p, w, m = c.get("price"), c.get("chg_1w"), c.get("chg_1m")
        if (c.get("kind") == "coin" and p and 0.97 < p < 1.03 and w is not None
                and m is not None and abs(w) < 0.6 and abs(m) < 1.0
                and (c.get("cap_usd") or 0) >= min_cap):
            out.append(c["coin"])
    return out


def fetch_cryptocap():
    """TradingView's own CRYPTOCAP dominance/total indices from the global
    scanner (one call). Returns {} on any failure -- the caller falls back to
    the board-derived dominance and labels it as such."""
    try:
        import tv_source
        res = tv_source.scan(list(CRYPTOCAP.values()),
                             columns=("close", "change", "Perf.W", "Perf.1M", "time"))
    except Exception as e:                                   # noqa: BLE001
        print(f"  WARN: CRYPTOCAP scanner read failed ({type(e).__name__}: {e})")
        return {}
    out = {}
    for k, tv in CRYPTOCAP.items():
        r = res.get(tv)
        if not r or r.get("close") is None:
            continue
        out[k] = r
    return out


def pts_change(close, perf_pct):
    """Change in POINTS of a percentage-valued index from its %-change: the
    earlier level is close / (1 + perf/100)."""
    if close is None or perf_pct is None or perf_pct <= -100:
        return None
    return close - close / (1 + perf_pct / 100.0)


def breadth_block(cset, btc):
    """Median coin and share of coins up / beating BTC, over the ex-stable,
    ex-wrapped constituent set (BTC included in the median/up counts, excluded
    from beat-BTC). Cap-weighted ex-BTC ('alts') added for the BTC-led vs
    alt-led read."""
    out = {"n": len(cset)}
    for k, lab in (("chg_1d", "1d"), ("chg_1w", "1w"), ("chg_1m", "1m")):
        vals = [c[k] for c in cset if c.get(k) is not None]
        out[f"median_chg_{lab}"] = round(statistics.median(vals), 2) if vals else None
        out[f"up_pct_{lab}"] = (round(100 * sum(v > 0 for v in vals) / len(vals), 1)
                                if vals else None)
        out[f"n_{lab}"] = len(vals)
        bv = btc.get(k) if btc else None
        others = [c[k] for c in cset if c.get(k) is not None and c is not btc]
        out[f"beat_btc_pct_{lab}"] = (round(100 * sum(v > bv for v in others) / len(others), 1)
                                      if others and bv is not None else None)
        out[f"alts_capw_chg_{lab}"] = wavg([(c[k], c["cap_usd"]) for c in cset if c is not btc])
    return out


def archive_upsert(row):
    """One row per UTC day in data/crypto_breadth.parquet; a later fetch on the
    same UTC day replaces the earlier one (it covers more of that day). The
    store only grows, so the rewrite goes through common.guarded_to_parquet with
    a 99% floor."""
    import pandas as pd
    new = pd.DataFrame([row])
    new["date"] = pd.to_datetime(new["date"])
    if ARCHIVE.exists():
        old = pd.read_parquet(ARCHIVE)
        old = old[old["date"] != new["date"].iloc[0]]
        df = pd.concat([old, new], ignore_index=True)
    else:
        df = new
    df = df.sort_values("date").reset_index(drop=True)
    common.guarded_to_parquet(df, ARCHIVE, floor=0.99, index=False)
    print(f"  archive {ARCHIVE.name}: {len(df)} UTC-day rows "
          f"({df['date'].min().date()} .. {df['date'].max().date()})")


def guarded_write_json(path, rows, method, as_of, extra=None, min_rows=1, floor=0.5):
    """Same never-regress-a-good-file instinct as common.guarded_to_parquet
    (which this lane may not edit), applied to a row-count-bearing JSON file:
    refuse to overwrite a file that already has rows with a frame that is empty,
    under min_rows, or under `floor` of the row count already on disk. The bad
    frame is quarantined next to the target rather than lost, and this raises so
    the calling shell step shows a nonzero exit -- every run_*.sh step already
    tolerates and logs a failed step rather than assuming success."""
    path = Path(path)
    existing_n = None
    if path.exists():
        try:
            existing_n = len(json.loads(path.read_text()).get("rows", []))
        except Exception:
            existing_n = None
    n = len(rows)
    if n < min_rows or (existing_n and n < floor * existing_n):
        qpath = path.with_name(path.stem + ".quarantine.json")
        qpath.write_text(json.dumps(
            {"as_of": str(as_of)[:10], "method": method, "rows": rows}, default=str))
        msg = (f"WARN: REFUSING to overwrite {path.name}: new frame has {n} rows "
               f"(existing {existing_n}, floor {floor:.0%}, min_rows {min_rows}) "
               f"-- wrote {qpath.name} instead. The store is unchanged.")
        print(msg)
        raise RuntimeError(msg)
    common.write_json(path, rows, method, as_of, extra=extra)


METHOD = (
    "Anonymous TradingView crypto scanner (scanner.tradingview.com/crypto/scan), a "
    "same-day SNAPSHOT -- as_of is the UTC date of the fetch (the UTC day the 1D "
    "change measures, from the prior UTC 00:00 close; fetched_at_utc and "
    "chg_1d_window_hours say how much of it is covered), not a market close "
    "(crypto trades 24/7). One row per (exchange, pair) listing in the raw "
    "feed; this file dedupes to ONE row per COIN, keyed on TradingView's own "
    "base_currency_desc (not the per-exchange ticker -- a few venues use "
    "non-standard base codes, e.g. Bitfinex's Tether pair is 'USTUSD', which "
    "fragments a naive ticker-suffix-strip across 3 buckets; verified live "
    "2026-09-04). The kept row per coin is whichever (exchange, pair) listing has "
    "the highest close*volume among that coin's currency==USD-quoted, type==spot "
    "listings -- market_cap_calc (and therefore coin identity/ranking here) is "
    "populated by TradingView ONLY on USD-quoted rows, not on the often-larger "
    "USDT-quoted trading (BINANCE:BTCUSDT reports market_cap_calc=null), so cap, "
    "price and vol_usd all come from the USD-fiat-pair side of each coin's market, "
    "not its total global volume -- read vol_usd as 'a floor against dead feeds', "
    "not 'this coin's true liquidity'. Sorted and ranked on market_cap_calc, never "
    "on raw volume (raw volume is coin-denominated and a top-by-volume sort surfaces "
    "DEX-pool and perpetual-future noise with near-zero real prices). Perpetuals "
    "(BTCUSD.P, BTCUSDT.P, ...) and DEX/AMM pairs are excluded structurally: both "
    "report market_cap_calc=null, which is also the type==spot + market_cap_calc>0 "
    "filter's job. vol_usd = close * volume on the kept row, standing in for the "
    "scanner's 24h_vol_cmc field, which -- like circulating_supply and volatility.D "
    "-- is schema-valid but always null and is not carried here. chg_1d is the "
    "scanner's `change`; chg_1w/1m/3m/6m/ytd are Perf.W/1M/3M/6M/YTD, all verified "
    "non-null across the board before use. Liquidity floor is deliberately low "
    "(see LIQ_FLOOR below) -- it is a dead-feed filter, not a real liquidity bar, "
    "for the same USD-quoted-only reason. composite is the cap-weighted mean "
    "(value*cap summed over cap summed) of each chg_* column over the board's "
    "top-150 coins EXCLUDING stablecoins, gold-backed tokens, wrapped/staked "
    "duplicates and tokenized stocks (listed per run in composite.excluded); "
    "composite_all keeps the old all-board definition. It is NOT an index level "
    "(no per-coin price history is seeded). breadth = median coin change and % of "
    "coins up / beating BTC over 1D/1W/1M on the same set. btc_dominance_pct is "
    "TradingView's CRYPTOCAP:BTC.D (TradingView top-125 dominance), with "
    "btc_dominance_board_pct (BTC cap / every deduped coin, incl. stablecoins) kept "
    "as the fallback. universe_coins is the deduped count BEFORE the liquidity "
    "floor; coins_cleared_floor is the count after it. A daily row is appended to "
    "data/crypto_breadth.parquet."
)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--top-n", type=int, default=TOP_N_DEFAULT)
    ap.add_argument("--liq-floor", type=float, default=LIQ_FLOOR_DEFAULT)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    t0 = time.time()

    print(f"scanning crypto (currency==USD, market_cap_calc>0, type==spot, "
          f"range={FETCH_RANGE})...")
    raw = scan("crypto", COLS, FILTERS, FETCH_RANGE, sort_by="market_cap_calc",
               min_rows=MIN_ROWS, label="crypto scan")
    print(f"  {len(raw)} raw (exchange, pair) rows")

    coins = build_coins(raw)
    coins.sort(key=lambda c: -(c["cap_usd"] or 0))
    print(f"  {len(coins)} unique coins after dedupe (base_currency_desc)")

    fetched = dt.datetime.now(dt.timezone.utc)
    for c in coins:
        c["kind"] = coin_kind(c["coin"])

    total_cap = sum(c["cap_usd"] for c in coins if c["cap_usd"])
    btc = next((c for c in coins if c["coin"] == "Bitcoin"), None)
    board_dom = (common.rnd(100 * btc["cap_usd"] / total_cap, 2)
                 if btc and total_cap else None)
    if btc is None:
        print("  WARN: no coin named 'Bitcoin' found in the fetched universe -- "
              "board dominance will be null. Check base_currency_desc still "
              "reads 'Bitcoin' for TradingView's crypto scan.")

    board = [c for c in coins if (c["vol_usd"] or 0) >= a.liq_floor]
    cleared = len(board)
    cut = len(coins) - cleared
    board = board[: a.top_n]
    for i, c in enumerate(board, 1):
        c["rank"] = i
    print(f"  liquidity floor ${a.liq_floor:,.0f}: {cleared} of {len(coins)} coins "
          f"cleared it (dropped {cut}); board = top {len(board)} of the survivors")

    def comp(cset):
        return {
            "n": len(cset),
            "total_cap_usd": common.rnd(sum(c["cap_usd"] for c in cset if c["cap_usd"]), 0),
            **{k: wavg([(c[k], c["cap_usd"]) for c in cset])
               for k in ("chg_1d", "chg_1w", "chg_1m", "chg_3m", "chg_6m", "chg_ytd")},
        }

    comp_all = board[:COMPOSITE_N]
    comp_ex = [c for c in comp_all if c["kind"] == "coin"]
    excl = [c for c in comp_all if c["kind"] != "coin"]
    composite = comp(comp_ex)
    composite.update({
        "basis": ("cap-weighted over the board's top-150 coins EXCLUDING stablecoins, "
                  "gold-backed tokens, wrapped/staked duplicates and tokenized stocks"),
        "excluded_n": len(excl),
        "excluded_cap_usd": common.rnd(sum(c["cap_usd"] or 0 for c in excl), 0),
        "excluded": [{"coin": c["coin"], "symbol": c["symbol"], "kind": c["kind"],
                      "cap_usd": c["cap_usd"]} for c in excl],
    })
    composite_all = comp(comp_all)
    composite_all["basis"] = "cap-weighted over all top-150 board rows (pre-2026-09-25 definition)"
    btc_row = next((c for c in comp_ex if c["coin"] == "Bitcoin"), None)
    breadth = breadth_block(comp_ex, btc_row)
    breadth["definition"] = (
        "Over the same ex-stable/ex-wrapped set as `composite`: median coin %-change, "
        "% of coins up, % beating Bitcoin (BTC itself excluded), and the cap-weighted "
        "change EXCLUDING Bitcoin (alts). 1D/1W/1M only: longer horizons are clipped on "
        "young listings (AUDIT D5). % above own 200-day is not computed (no per-coin history).")
    suspects = peg_suspects(board)
    if suspects:
        print(f"  WARN: unlisted coins trading like a $1 peg (add to EXCLUDE_STABLE?): {suspects}")

    cap = fetch_cryptocap()
    bd = cap.get("btc_d", {})
    tv_dom = common.rnd(bd.get("close"), 2) if bd else None
    dominance = {
        "btc_d_tv": tv_dom,
        "btc_d_chg_1d_pts": common.rnd(pts_change(bd.get("close"), bd.get("change")), 2) if bd else None,
        "btc_d_chg_1w_pts": common.rnd(pts_change(bd.get("close"), bd.get("Perf.W")), 2) if bd else None,
        "btc_d_chg_1m_pts": common.rnd(pts_change(bd.get("close"), bd.get("Perf.1M")), 2) if bd else None,
        "usdt_d_tv": common.rnd(cap.get("usdt_d", {}).get("close"), 2) if cap.get("usdt_d") else None,
        "usdt_d_chg_1m_pts": (common.rnd(pts_change(cap["usdt_d"].get("close"),
                                                     cap["usdt_d"].get("Perf.1M")), 2)
                              if cap.get("usdt_d") else None),
        "total_cap_tv_usd": common.rnd(cap.get("total", {}).get("close"), 0) if cap.get("total") else None,
        "total_chg_1w": common.rnd(cap.get("total", {}).get("Perf.W"), 2) if cap.get("total") else None,
        "btc_d_board": board_dom,
        "source": DOM_LABEL if tv_dom is not None else
                  "FALLBACK: board-derived (BTC cap / all deduped coins) -- CRYPTOCAP:BTC.D unavailable this run",
    }
    btc_dominance_pct = tv_dom if tv_dom is not None else board_dom
    if tv_dom is not None and board_dom is not None:
        print(f"  dominance: TV BTC.D {tv_dom}% vs board-derived {board_dom}% "
              f"(gap {tv_dom - board_dom:+.2f} pt)")

    window_h = round((fetched - fetched.replace(hour=0, minute=0, second=0, microsecond=0))
                     .total_seconds() / 3600, 2)
    as_of = fetched.date().isoformat()
    fetched_iso = fetched.isoformat(timespec="seconds").replace("+00:00", "Z")
    print(f"\nas_of={as_of} (UTC day)  fetched_at_utc={fetched_iso}  1D window={window_h}h  "
          f"board={len(board)} coins  btc_dominance={btc_dominance_pct}% ({dominance['source'][:24]})")
    print(f"composite ex-stable/wrapped n={composite['n']} 1d={composite['chg_1d']} "
          f"1w={composite['chg_1w']} 1m={composite['chg_1m']}  |  all-board 1w={composite_all['chg_1w']}")
    print(f"breadth: median 1d/1w/1m={breadth['median_chg_1d']}/{breadth['median_chg_1w']}/"
          f"{breadth['median_chg_1m']}  up% 1w/1m={breadth['up_pct_1w']}/{breadth['up_pct_1m']}  "
          f"beat-BTC% 1m={breadth['beat_btc_pct_1m']}")
    print(f"excluded from composite ({len(excl)}): " +
          ", ".join(f"{c['symbol']}[{c['kind']}]" for c in excl))
    print("top 8:")
    for c in board[:8]:
        print(f"  {c['rank']:>3} {c['symbol']:<8} {c['coin']:<22} "
              f"cap=${c['cap_usd']:>16,.0f}  price=${c['price']!s:>12}  "
              f"1d={c['chg_1d']!s:>7}  1w={c['chg_1w']!s:>7}  1m={c['chg_1m']!s:>7}  "
              f"ytd={c['chg_ytd']!s:>8}  vol=${c['vol_usd']:>12,.0f}  ex={c['ref_exchange']}")

    if a.dry_run:
        print("dry run -- nothing written")
        return

    extra = {
        "fetched_at_utc": fetched_iso,
        "as_of_basis": ("UTC calendar date of the fetch = the UTC day the 1D change "
                        "measures (from the prior UTC 00:00 close)"),
        "chg_1d_window_hours": window_h,
        "composite": composite,
        "composite_all": composite_all,
        "breadth": breadth,
        "dominance": dominance,
        "btc_dominance_pct": btc_dominance_pct,
        "btc_dominance_label": dominance["source"],
        "btc_dominance_board_pct": board_dom,
        "liquidity_floor_usd": a.liq_floor,
        "universe_coins": len(coins),          # PRE-floor deduped count (unchanged meaning)
        "coins_cleared_floor": cleared,        # post-floor count (AUDIT D7)
        "coins_dropped_floor": cut,
        "universe_cap_usd": common.rnd(total_cap, 0),
        "peg_suspects": suspects,
    }
    guarded_write_json(OUT_JSON, board, METHOD, as_of, extra=extra, min_rows=50)

    arow = {
        "date": as_of, "fetched_at_utc": fetched_iso, "chg_1d_window_hours": window_h,
        "n_composite": composite["n"], "n_board": len(board),
        "n_cleared_floor": cleared, "n_universe": len(coins),
        "composite_ex_1d": composite["chg_1d"], "composite_ex_1w": composite["chg_1w"],
        "composite_ex_1m": composite["chg_1m"], "composite_ex_3m": composite["chg_3m"],
        "composite_ex_ytd": composite["chg_ytd"],
        "composite_all_1w": composite_all["chg_1w"],
        "alts_capw_1d": breadth["alts_capw_chg_1d"], "alts_capw_1w": breadth["alts_capw_chg_1w"],
        "alts_capw_1m": breadth["alts_capw_chg_1m"],
        "median_1d": breadth["median_chg_1d"], "median_1w": breadth["median_chg_1w"],
        "median_1m": breadth["median_chg_1m"],
        "up_pct_1d": breadth["up_pct_1d"], "up_pct_1w": breadth["up_pct_1w"],
        "up_pct_1m": breadth["up_pct_1m"],
        "beat_btc_pct_1w": breadth["beat_btc_pct_1w"], "beat_btc_pct_1m": breadth["beat_btc_pct_1m"],
        "btc_chg_1d": btc_row["chg_1d"] if btc_row else None,
        "btc_chg_1w": btc_row["chg_1w"] if btc_row else None,
        "btc_chg_1m": btc_row["chg_1m"] if btc_row else None,
        "btc_d_tv": dominance["btc_d_tv"], "btc_d_board": board_dom,
        "usdt_d_tv": dominance["usdt_d_tv"], "total_cap_tv_usd": dominance["total_cap_tv_usd"],
    }
    try:
        archive_upsert(arow)
    except Exception as e:                                   # noqa: BLE001
        print(f"  WARN: breadth archive not written ({type(e).__name__}: {e}) -- crypto.json is fine")
    print(f"runtime {time.time() - t0:.1f}s")

if __name__ == "__main__":
    main()
