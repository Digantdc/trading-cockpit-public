"""IPO monitor — Pre-IPO watch source: Hyperliquid pre-IPO perpetuals, Polymarket and Kalshi odds.

Spec: state/briefs/ipo-monitor.md §3 (Pre-IPO watch row), §4 "Market-implied valuation", §5
`pre_ipo`, §7 source-module contract, §8 honesty rules. Lane reports:
state/research/ipo/pre_ipo_markets.md §1, §3, §8-9 and probe_public_feeds.md §4-5.
Stdlib + ipo_common only. Everything here is MARKET-IMPLIED: cash-settled synthetics and event
contracts on companies whose shares do not trade yet. Nothing in this module is, or may be copied
into, a post-listing price field (those come from TradingView in build_ipo).

fetch(http, today) -> {"pre_ipo": [ENTRY…], "sources": [per-venue status…], "stats": {…}}
  ENTRY = {"company", "anchor": {"round_date","round_val_usd_bn","filed_status"},
           "venues": [{"venue","coin","unit","value","oracle","oi_usd","vol24_usd","funding_1h",
                       "asof","quality","url"}],
           "odds": [{"venue","question","prob","vol_usd","end","rule","url"}],
           "brackets": [{"label","prob"}]}                                            (spec §5)
  odds.rule is "first trade" (Polymarket "IPO by"), "confirmation" (Kalshi), "pricing"
  (Polymarket's offer-valuation buckets; called "ipo price" before v1.1) or "largest IPO market
  cap" (the "Largest IPO of <year>" topic: it pays on whose IPO is the biggest, not on a first trade).
  An entry that is a market question and not a company ("Largest IPO of 2026") carries the extra
  key "kind": "topic" and anchor.filed_status null: it has no filing stage, so no stage pill.
  "sources" / "stats" are extras for the Sources footer (ids hyperliquid, polymarket, kalshi):
  the three hosts fail independently — one down host only empties its own part; all three down
  raises IpoFetchError so the runner keeps the previous snapshot.

FEEDS (all public JSON, no key, no login; 11 requests a night = 4 + 1 + 6)
(a) Hyperliquid  POST https://api.hyperliquid.xyz/info
      {"type":"perpDexs"} -> [null, {name, fullName, assetToStreamingOiCap:[["dex:COIN", cap]…]}…]
      {"type":"metaAndAssetCtxs","dex":D} -> [{universe:[{name:"dex:COIN", isDelisted?}…]},
          [{markPx, oraclePx, openInterest (contracts), dayNtlVlm (USD), funding (per hour)}…]]
    Dexes scanned: io and xyz always, plus up to HL_MAX_EXTRA_DEXES other dexes that list a seed
    coin name (today: para, whose para:ANTH is delisted). vntl (Ventuals) was sunset on
    2026-06-15 with every asset delisted and is not scanned. A venue row is written only when the
    coin maps to a seed that is not listed, the asset is not delisted, 24h volume > 0 and the
    dex's unit is known (HL_DEX_UNIT: io / vntl = "val_usd_bn", $1 of price = $1B of valuation;
    xyz = "per_share"). A live seed coin on an unmapped dex is reported in stats
    (hl_unit_unmapped) instead of being published with a guessed unit.
    value = markPx · oracle = oraclePx · oi_usd = openInterest × markPx · vol24_usd = dayNtlVlm ·
    funding_1h = funding · asof = fetch time · quality A (OI >= $20M) / B (>= $5M) / C (>= $1M) /
    D; a mark more than 5% away from its oracle is forced to D (the signature of the Ventuals
    oracle failure of 2026-05-28). Post-IPO equity perps (xyz:SPCX, xyz:CBRS — seeds flagged
    `listed`) are skipped: after listing the price comes from TradingView only.
(b) Polymarket Gamma  GET https://gamma-api.polymarket.com/events?tag_id=102599&closed=false
      &limit=50&order=volume24hr&ascending=false   (one ~1.6 MB reply, 37 events on 2026-10-13)
    Event -> seed by slug prefix (SEEDS[..]["pm"]). outcomes / outcomePrices are JSON strings;
    prob = price of the "Yes" outcome. A market is used only when it is open, active, has traded
    and its bid-ask spread is <= 0.30 (dead books quote a meaningless mid: on 2026-10-13 the
    Stripe and Databricks cap brackets "sum" to 3.4 and 3.8).
      "<X> IPO by …" ladder    -> odds, rule "first trade" (resolves when shares are listed and
                                  open for trading by 11:59 PM ET on the date)
      "… IPO Closing Market Cap" bracket sets -> brackets [{label, prob}] from ONE set per company:
                                  complete, coherent (probabilities sum to 0.80–1.25), event volume
                                  >= $5k, and of those the set whose largest single bucket is
                                  smallest (the most resolved view); its "No IPO by …" bucket
                                  is left out of the histogram (caps only) AND of the odds
      "What will X's IPO valuation be?" -> the two most likely buckets as odds, rule "pricing"
                                  (resolves on the final offer price in the prospectus — not a
                                  trading price; a third rule value beside the two in spec §5)
      "Largest IPO by market cap in <year>" -> its own entry "Largest IPO of <year>", odds only
                                  (up to 5 names at >= 1%), anchor all null, kind "topic".
    Negated markets ("Will X NOT IPO by <date>?" — the bracket sets' "No IPO" bucket, or a
    ladder rung phrased that way) are never written to odds: beside "Will X IPO by <date>?"
    their Yes bar would show the chance of NOT listing. They are counted
    (stats.pm_not_ipo_dropped) and the count is said in the Polymarket line of the Sources
    footer.
(c) Kalshi  GET https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=<T>
    One call per seed series (6, cap 8). Active markets only; prob = mid of yes_bid_dollars /
    yes_ask_dollars (an empty 0–1 book or a spread > 0.30 is skipped); vol_usd = volume_fp ×
    notional_value_dollars (contracts × $1 face, not premium paid); end = the day before the
    "Before <date>" sub-title (else close_time); question from rules_primary ("If Anthropic
    confirms an IPO before Jan 1, 2027, …"); rule "confirmation".
    Kalshi pays on a CONFIRMED IPO, Polymarket on the FIRST TRADE — never averaged, kept as
    separate rows.
Ladders are thinned for the card (select_rungs): rungs under 1% are dropped, the longest-dated
rung is always kept, and when more than 4 remain the longest-dated plus the 3 most-traded stay.
`end` is the last calendar day that still counts, in US Eastern time (both venues close at
11:59 PM ET, so Polymarket "by December 31" and Kalshi "before Jan 1" both read 12-31).

STORAGE  raw replies under data/ipo/raw/preipo/<YYYYMMDD>/ (Http cache; the Polymarket reply is
rewritten there in slimmed form — every event, only the keys the parser reads, ~1.6 MB -> ~0.1 MB);
the day's entries are appended to data/ipo/history/preipo/<YYYYMMDD>.json on every live run
(venues and odds only expose "now", so the series is built by these daily files).

Run:  python3 pipeline/ipo_src_preipo.py [--offline] [--data-dir DIR] [-v]
      (--offline replays the newest raw copies and writes no history).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys

import ipo_common as ic

try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:  # noqa: BLE001 — no tz database: fixed EST is at most one hour off at 11:59 PM
    _ET = dt.timezone(dt.timedelta(hours=-5))

HL_URL = "https://api.hyperliquid.xyz/info"
PM_URL = ("https://gamma-api.polymarket.com/events?tag_id=102599&closed=false&limit=50"
          "&order=volume24hr&ascending=false")
KALSHI_URL = "https://api.elections.kalshi.com/trade-api/v2/markets"
RAW = "preipo"

SOURCE = {"id": "preipo", "name": "Pre-IPO watch — Hyperliquid perps, Polymarket, Kalshi",
          "url": HL_URL, "kind": "market_implied", "markets": ["Pre-IPO"]}
SUB_SOURCES = (
    {"id": "hyperliquid", "name": "Hyperliquid pre-IPO perps (io, xyz dexes)", "url": HL_URL,
     "kind": "market_implied", "markets": ["Pre-IPO"],
     "note": "Cash-settled synthetics: mark, oracle, open interest, 24h volume, funding. "
             "Never a post-listing price."},
    {"id": "polymarket", "name": "Polymarket Gamma events (tag ipo)",
     "url": "https://gamma-api.polymarket.com/events?tag_id=102599", "kind": "market_implied",
     "markets": ["Pre-IPO"],
     "note": "'IPO by' markets resolve on the first trade on a public exchange; cap brackets on "
             "the first-day closing market cap."},
    {"id": "kalshi", "name": "Kalshi IPO series", "url": KALSHI_URL, "kind": "market_implied",
     "markets": ["Pre-IPO"],
     "note": "Resolves on CONFIRMATION of an IPO — a different rule from Polymarket; never averaged."},
)

# ---------------------------------------------------------------------------- seed map
# One dict per company; add a line to follow another name. Keys:
#   hl        exact Hyperliquid coins ("dex:COIN")       hl_names  extra coin names on any dex
#   pm        Polymarket event-slug prefixes             kalshi    Kalshi series ticker
#   anchor    last primary round / filing stage (hand-maintained; None = not known)
#   listed    True once the shares trade -> the company leaves the watch entirely
SEEDS = (
    {"company": "Anthropic", "hl": ("io:ANTH", "xyz:ANTH"), "hl_names": ("ANTHROPIC",),
     "pm": ("anthropic-ipo", "what-will-anthropics-ipo"), "kalshi": "KXIPOANTHROPIC",
     "anchor": {"round_date": "2026-05-28", "round_val_usd_bn": 965.0}},
    {"company": "OpenAI", "hl": ("io:OAI", "xyz:OAI"), "hl_names": ("OPENAI",),
     "pm": ("openai-ipo", "what-will-openais-ipo"), "kalshi": "KXIPOOPENAI",
     "anchor": {"round_date": "2026-03-31", "round_val_usd_bn": 852.0}},
    {"company": "Oura", "hl": ("xyz:OURA",), "pm": ("oura-ipo",), "kalshi": "KXIPOOURA",
     "anchor": {"filed_status": "s1"}},
    {"company": "Stripe", "pm": ("stripe-ipo",), "kalshi": "KXSTRIPEIPO"},
    {"company": "Databricks", "pm": ("databricks-ipo",), "kalshi": "KXDATABRICKS"},
    {"company": "Discord", "pm": ("discord-ipo",), "kalshi": "KXIPODISCORD"},
    {"company": "SpaceX", "listed": True, "hl": ("xyz:SPCX",), "hl_names": ("SPACEX",)},
    {"company": "Cerebras", "listed": True, "hl": ("xyz:CBRS",), "hl_names": ("CEREBRAS",)},
)

HL_ALWAYS_DEXES = ("io", "xyz")
HL_DEX_UNIT = {"io": "val_usd_bn", "vntl": "val_usd_bn", "xyz": "per_share"}
HL_SUNSET_DEXES = ("vntl",)              # Ventuals: shut down 2026-06-15, all assets delisted
HL_MAX_EXTRA_DEXES = 2
HL_MAX_ORACLE_GAP = 0.05
QUALITY_OI = (("A", 20e6), ("B", 5e6), ("C", 1e6))   # open interest in USD; below the last -> D
MIN_PROB = 0.01
MAX_SPREAD = 0.30
MAX_RUNGS = 4
PM_BRACKET_MIN_VOL = 5000.0
PM_BRACKET_SUM = (0.80, 1.25)
PM_VALUATION_TOP = 2
PM_LARGEST_TOP = 5
PM_PAGE_LIMIT = 50
KALSHI_MAX_SERIES = 8

STATS: dict = {}


# ---------------------------------------------------------------------------- small helpers
def _f(v) -> float | None:
    """float(v), or None for blanks, bools, junk and non-finite values."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _bump(stats, key, n=1):
    if stats is not None:
        stats[key] = stats.get(key, 0) + n


def _note(stats, key, item):
    if stats is not None:
        stats.setdefault(key, []).append(item)


def _tally(stats, key, sub):
    if stats is not None:
        d = stats.setdefault(key, {})
        d[sub] = d.get(sub, 0) + 1


def et_day(stamp) -> str | None:
    """ISO instant -> 'YYYY-MM-DD' in US Eastern time (the venues' deadlines are 11:59 PM ET, so
    2027-01-01T04:59:00Z is the 31 December deadline). A midnight-UTC stamp is a bare date."""
    if not stamp:
        return None
    s = str(stamp).strip()
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return ic.date(s)
    if t.tzinfo is None:
        return t.date().isoformat()
    if (t.hour, t.minute, t.second) == (0, 0, 0) and not t.utcoffset():
        return t.date().isoformat()
    return t.astimezone(_ET).date().isoformat()


def _anchor(seed) -> dict:
    a = seed.get("anchor") or {}
    return {"round_date": a.get("round_date"), "round_val_usd_bn": a.get("round_val_usd_bn"),
            "filed_status": a.get("filed_status") or ("listed" if seed.get("listed") else "private")}


def _seed_coin_names(seed) -> set:
    names = {str(c).split(":", 1)[-1].upper() for c in seed.get("hl", ())}
    names.update(str(n).upper() for n in seed.get("hl_names", ()))
    return names


def seed_for_coin(coin, seeds=SEEDS):
    """'io:ANTH' -> its seed: the exact coin first, then the coin name on any dex ('para:ANTH')."""
    c = str(coin or "").strip()
    for s in seeds:
        if c in s.get("hl", ()):
            return s
    name = c.split(":", 1)[-1].upper()
    if not name:
        return None
    for s in seeds:
        if name in _seed_coin_names(s):
            return s
    return None


def seed_for_slug(slug, seeds=SEEDS):
    """Polymarket event slug -> seed with the longest matching slug prefix, else None."""
    slug = str(slug or "").lower()
    best, best_len = None, 0
    for s in seeds:
        for p in s.get("pm", ()):
            if slug.startswith(p) and len(p) > best_len:
                best, best_len = s, len(p)
    return best


def select_rungs(rows, max_rungs=MAX_RUNGS, min_prob=MIN_PROB, stats=None) -> list[dict]:
    """Thin a date ladder for the card: sorted by deadline; rungs under min_prob are dropped; the
    longest-dated rung always stays; over max_rungs -> the longest-dated + the most-traded rest."""
    rows = sorted((r for r in rows if r.get("prob") is not None),
                  key=lambda r: (r.get("end") or "9999-12-31", r["prob"]))
    if not rows:
        return []
    last, rest = rows[-1], rows[:-1]
    keep = [r for r in rest if r["prob"] >= min_prob]
    if len(keep) > max_rungs - 1:
        keep = sorted(keep, key=lambda r: -(r.get("vol_usd") or 0.0))[:max_rungs - 1]
    _bump(stats, "rungs_thinned", len(rest) - len(keep))
    return sorted(keep + [last], key=lambda r: (r.get("end") or "9999-12-31", r["prob"]))


# ---------------------------------------------------------------------------- (a) Hyperliquid
def quality_letter(oi_usd, mark=None, oracle=None) -> str:
    """A (OI >= $20M) / B (>= $5M) / C (>= $1M) / D; D as well when mark and oracle disagree by
    more than HL_MAX_ORACLE_GAP (a broken oracle makes every other number on the row unsafe)."""
    if mark and oracle and abs(mark / oracle - 1.0) > HL_MAX_ORACLE_GAP:
        return "D"
    if oi_usd is None:
        return "D"
    for letter, floor in QUALITY_OI:
        if oi_usd >= floor:
            return letter
    return "D"


def hl_dexes_to_scan(perp_dexs, seeds=SEEDS, stats=None) -> list[str]:
    """Dex names to query: io and xyz (when the venue still lists them, or when the dex list is
    unavailable), then other dexes carrying a not-yet-listed seed coin name, capped."""
    dexs = [d for d in (perp_dexs or []) if isinstance(d, dict) and d.get("name")]
    known = [str(d["name"]) for d in dexs]
    scan = [d for d in HL_ALWAYS_DEXES if not known or d in known]
    extra = []
    for d in dexs:
        name = str(d["name"])
        if name in scan or name in HL_SUNSET_DEXES:
            continue
        for pair in d.get("assetToStreamingOiCap") or []:
            coin = pair[0] if isinstance(pair, (list, tuple)) and pair else pair
            seed = seed_for_coin(coin, seeds) if isinstance(coin, str) else None
            if seed is not None and not seed.get("listed"):
                extra.append(name)
                break
    for name in extra[HL_MAX_EXTRA_DEXES:]:
        _note(stats, "hl_dex_not_scanned", name)
    return scan + extra[:HL_MAX_EXTRA_DEXES]


def parse_hl_meta(payload, dex, asof, seeds=SEEDS, stats=None) -> list[tuple[str, dict]]:
    """One metaAndAssetCtxs reply -> [(company, venue row)] for live, traded, unit-known seed coins."""
    try:
        universe, ctxs = payload[0]["universe"], payload[1]
        if not isinstance(universe, list) or not isinstance(ctxs, list):
            raise TypeError("universe / contexts are not lists")
    except (TypeError, KeyError, IndexError):
        _note(stats, "errors", f"hyperliquid {dex}: unexpected metaAndAssetCtxs shape")
        return []
    out = []
    for u, c in zip(universe, ctxs):
        if not isinstance(u, dict) or not isinstance(c, dict) or not u.get("name"):
            _bump(stats, "hl_malformed")
            continue
        coin = str(u["name"])
        if ":" not in coin:
            coin = f"{dex}:{coin}"
        seed = seed_for_coin(coin, seeds)
        if seed is None:
            continue
        if seed.get("listed"):
            _note(stats, "hl_skipped_listed", coin)
            continue
        if u.get("isDelisted"):
            _note(stats, "hl_delisted", coin)
            continue
        mark, vol = _f(c.get("markPx")), _f(c.get("dayNtlVlm"))
        if mark is None or mark <= 0:
            _bump(stats, "hl_malformed")
            continue
        if not vol or vol <= 0:
            _note(stats, "hl_zero_volume", coin)
            continue
        unit = HL_DEX_UNIT.get(dex)
        if unit is None:
            _note(stats, "hl_unit_unmapped", coin)
            continue
        oracle, oi = _f(c.get("oraclePx")), _f(c.get("openInterest"))
        oi_usd = round(oi * mark, 2) if oi is not None else None
        if oracle and abs(mark / oracle - 1.0) > HL_MAX_ORACLE_GAP:
            _note(stats, "hl_oracle_gap", coin)
        out.append((seed["company"], {
            "venue": f"HL-{dex}", "coin": coin, "unit": unit, "value": mark, "oracle": oracle,
            "oi_usd": oi_usd, "vol24_usd": round(vol, 2), "funding_1h": _f(c.get("funding")),
            "asof": asof, "quality": quality_letter(oi_usd, mark, oracle),
            "url": f"https://app.hyperliquid.xyz/trade/{coin}"}))
    return out


# ---------------------------------------------------------------------------- (b) Polymarket
_PM_EVENT_KEYS = ("id", "slug", "title", "endDate", "closed", "active", "negRisk", "volume",
                  "volume24hr", "liquidity")
_PM_MARKET_KEYS = ("question", "groupItemTitle", "groupItemThreshold", "outcomes", "outcomePrices",
                   "volumeNum", "endDate", "closed", "active", "bestBid", "bestAsk", "lastTradePrice")


def slim_pm_events(events) -> list[dict]:
    """The Gamma reply reduced to the keys the parser reads (the raw-archive and fixture format)."""
    out = []
    for e in events or []:
        if not isinstance(e, dict):
            continue
        s = {k: e[k] for k in _PM_EVENT_KEYS if k in e}
        s["markets"] = [{k: m[k] for k in _PM_MARKET_KEYS if k in m}
                        for m in (e.get("markets") or []) if isinstance(m, dict)]
        out.append(s)
    return out


def _json_list(v):
    """Gamma sends outcomes / outcomePrices as JSON-encoded strings; real lists pass through."""
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            x = json.loads(v)
        except ValueError:
            return None
        return x if isinstance(x, list) else None
    return None


def pm_yes_prob(market) -> tuple[float | None, str | None]:
    """(price of the Yes outcome, None), or (None, why): closed | inactive | malformed | untraded
    | wide (bid-ask spread over MAX_SPREAD — the quoted price is the midpoint of an empty book)."""
    if not isinstance(market, dict):
        return None, "malformed"
    if market.get("closed"):
        return None, "closed"
    if market.get("active") is False:
        return None, "inactive"
    outcomes, prices = _json_list(market.get("outcomes")), _json_list(market.get("outcomePrices"))
    if not outcomes or not prices or len(outcomes) != len(prices):
        return None, "malformed"
    idx = next((i for i, o in enumerate(outcomes) if str(o).strip().lower() == "yes"), None)
    p = _f(prices[idx]) if idx is not None else None
    if p is None or not 0.0 <= p <= 1.0:
        return None, "malformed"
    vol = _f(market.get("volumeNum"))
    if vol is None:
        vol = _f(market.get("volume"))
    if not vol or vol <= 0:
        return None, "untraded"
    bid, ask = _f(market.get("bestBid")), _f(market.get("bestAsk"))
    if bid is not None and ask is not None and ask - bid > MAX_SPREAD:
        return None, "wide"
    return p, None


RULE_LARGEST = "largest IPO market cap"


def pm_negated(*texts) -> bool:
    """True for a market that pays when the IPO does NOT happen ("Will Oura not IPO before January
    2027?", a "No IPO by December 31, 2027" bucket). Its Yes price is the chance of no listing.
    The wording test is ipo_common's, shared with build_ipo's last check."""
    return ic.negated_ipo_question(*texts)


def pm_event_kind(event) -> str | None:
    """largest | ladder | close_cap | ipo_val | None, from the event title / slug."""
    title, slug = str(event.get("title") or ""), str(event.get("slug") or "").lower()
    if slug.startswith("largest-ipo-by-market-cap") or re.search(r"\blargest ipo\b", title, re.I):
        return "largest"
    if re.search(r"\bIPO by\b", title, re.I):
        return "ladder"
    if re.search(r"closing market cap", title, re.I):
        return None if re.search(r"\b(above|below|higher|or)\b", title, re.I) else "close_cap"
    if re.search(r"\bIPO valuation\b", title, re.I):
        return "ipo_val"
    return None


def _pm_threshold(m) -> float:
    t = _f(m.get("groupItemThreshold")) if isinstance(m, dict) else None
    return t if t is not None else 1e9


def _pm_row(event, market, prob, rule) -> dict:
    vol = _f(market.get("volumeNum"))
    if vol is None:
        vol = _f(market.get("volume"))
    end = et_day(market.get("endDate")) or et_day(event.get("endDate")) \
        or ic.date(market.get("groupItemTitle"))
    return {"venue": "PM", "question": str(market.get("question") or event.get("title") or "").strip(),
            "prob": round(prob, 4), "vol_usd": round(vol, 2) if vol is not None else None,
            "end": end, "rule": rule, "url": f"https://polymarket.com/event/{event.get('slug')}"}


def bracket_label(title) -> str:
    """'$1.25–$1.5T' -> '1.25–1.5T'; '<$7.5B' -> '<7.5B'; '$150B-$200B' -> '150B–200B'."""
    s = re.sub(r"\s+", " ", str(title or "").replace("$", "")).strip()
    return re.sub(r"(?<=[0-9A-Za-z])\s*[-\u2010-\u2015]\s*(?=[0-9.])", "\u2013", s)


def _pm_bucket_set(event, stats=None) -> dict | None:
    """A mutually-exclusive bucket event -> {"slug","rows":[(market, label, prob)],"no_ipo":(market,
    prob)|None,"peak","vol"}; None (with the reason in stats) when the set is incomplete, thin,
    barely traded or incoherent — a histogram with a hole or with mid-of-empty-book prices misleads."""
    slug = str(event.get("slug") or "")
    rows, no_ipo, why = [], None, None
    for m in sorted((m for m in event.get("markets") or [] if isinstance(m, dict)), key=_pm_threshold):
        p, reason = pm_yes_prob(m)
        if p is None:
            _tally(stats, "pm_markets_skipped", reason)
            if reason != "closed":
                why = why or f"incomplete ({reason})"
            continue
        title = str(m.get("groupItemTitle") or "").strip()
        if re.match(r"no ipo\b", title, re.I) or pm_negated(title):
            no_ipo = (m, p)                     # the "no listing" bucket: never a bar, never an odds row
        else:
            rows.append((m, bracket_label(title), p))
    total = sum(p for _, _, p in rows) + (no_ipo[1] if no_ipo else 0.0)
    vol = _f(event.get("volume"))
    if vol is None:
        vol = sum(_f(m.get("volumeNum")) or 0.0 for m, _, _ in rows)
    if why is None and len(rows) < 3:
        why = "fewer than 3 buckets"
    if why is None and vol < PM_BRACKET_MIN_VOL:
        why = f"volume ${vol:,.0f} under ${PM_BRACKET_MIN_VOL:,.0f}"
    if why is None and not PM_BRACKET_SUM[0] <= total <= PM_BRACKET_SUM[1]:
        why = f"probabilities sum to {total:.2f}"
    if why is not None:
        if stats is not None:
            stats.setdefault("pm_sets_rejected", {})[slug] = why
        return None
    peak = max([p for _, _, p in rows] + ([no_ipo[1]] if no_ipo else []))
    return {"slug": slug, "event": event, "rows": rows, "no_ipo": no_ipo, "peak": peak, "vol": vol}


def _pm_largest(event, stats=None) -> dict | None:
    rows = []
    for m in event.get("markets") or []:
        p, reason = pm_yes_prob(m)
        if p is None:
            _tally(stats, "pm_markets_skipped", reason)
        elif pm_negated(m.get("question"), m.get("groupItemTitle")):
            _bump(stats, "pm_not_ipo_dropped")
        elif p >= MIN_PROB:
            # not "first trade": this market pays on whose IPO is the largest, and says so on hover
            rows.append(_pm_row(event, m, p, RULE_LARGEST))
    rows.sort(key=lambda r: (-r["prob"], -(r["vol_usd"] or 0.0)))
    if not rows:
        return None
    y = re.search(r"\b(20\d\d)\b", f"{event.get('title') or ''} {event.get('slug') or ''}")
    # a market question, not a company: kind "topic" and no filing stage (the tab draws no stage pill)
    return {"company": f"Largest IPO of {y.group(1)}" if y else "Largest IPO", "kind": "topic",
            "anchor": {"round_date": None, "round_val_usd_bn": None, "filed_status": None},
            "venues": [], "odds": rows[:PM_LARGEST_TOP], "brackets": []}


def parse_pm_events(events, seeds=SEEDS, stats=None) -> dict:
    """Gamma events -> {"odds": {company: [ladder rows…]}, "extra": {company: [offer-valuation
    rows…]}, "brackets": {company: [{label, prob}…]}, "largest": ENTRY | None}. Negated markets
    ("… not IPO by …") are counted in stats["pm_not_ipo_dropped"] and never returned.
    Tolerant: an unusable market or event is counted, never raised."""
    out = {"odds": {}, "extra": {}, "brackets": {}, "largest": None}
    extra, cap_sets = out["extra"], {}
    events = [e for e in (events or []) if isinstance(e, dict)]
    if stats is not None:
        stats["pm_events"] = len(events)
        if len(events) >= PM_PAGE_LIMIT:
            stats["pm_page_full"] = True        # a seed event may sit on a second page
    for ev in events:
        if ev.get("closed"):
            continue
        try:
            kind = pm_event_kind(ev)
            if kind == "largest":
                out["largest"] = _pm_largest(ev, stats) or out["largest"]
                continue
            seed = seed_for_slug(ev.get("slug"), seeds)
            if seed is None or seed.get("listed"):
                continue
            company = seed["company"]
            _bump(stats, "pm_events_seed")
            if kind == "ladder":
                rungs = []
                for m in ev.get("markets") or []:
                    p, reason = pm_yes_prob(m)
                    if p is None:
                        _tally(stats, "pm_markets_skipped", reason)
                    elif pm_negated(m.get("question"), m.get("groupItemTitle")):
                        _bump(stats, "pm_not_ipo_dropped")      # its Yes is the chance of NO listing
                    else:
                        rungs.append(_pm_row(ev, m, p, "first trade"))
                rungs = select_rungs(rungs, stats=stats)
                if rungs:
                    out["odds"].setdefault(company, []).extend(rungs)
            elif kind == "close_cap":
                s = _pm_bucket_set(ev, stats)
                if s:
                    cap_sets.setdefault(company, []).append(s)
            elif kind == "ipo_val":
                s = _pm_bucket_set(ev, stats)
                top = sorted(s["rows"], key=lambda r: -r[2])[:PM_VALUATION_TOP] if s else []
                top = [_pm_row(ev, m, p, "pricing") for m, _, p in top if p >= MIN_PROB]
                if top:
                    extra.setdefault(company, []).extend(top)
            else:
                _bump(stats, "pm_events_other")
        except Exception as e:  # noqa: BLE001 — one odd event must not sink the feed
            _note(stats, "errors", f"polymarket {ev.get('slug')}: {type(e).__name__}: {e}")
    for company, sets in cap_sets.items():
        best = min(sets, key=lambda s: (s["peak"], -s["vol"]))
        out["brackets"][company] = [{"label": lab, "prob": round(p, 4)} for _, lab, p in best["rows"]]
        if stats is not None:
            stats.setdefault("pm_bracket_event", {})[company] = best["slug"]
        if best["no_ipo"]:
            # v1.1: the set's "No IPO by …" bucket used to be an odds row with rule "first trade"; in
            # the "IPO by" ladder its bar read as a chance of listing. It is left out and counted.
            _bump(stats, "pm_not_ipo_dropped")
    return out


# ---------------------------------------------------------------------------- (c) Kalshi
def kalshi_mid(bid, ask) -> float | None:
    """Mid of the yes bid / ask in dollars; None for a missing side, a crossed book, an empty book
    (no real bid and an ask at $0.99+) or a spread over MAX_SPREAD."""
    bid, ask = _f(bid), _f(ask)
    if bid is None or ask is None or not 0.0 <= bid <= ask <= 1.0:
        return None
    if (bid <= 0.0 and ask >= 0.99) or ask - bid > MAX_SPREAD:
        return None
    return round((bid + ask) / 2.0, 4)


def _kalshi_question(m) -> str:
    rules = str(m.get("rules_primary") or "")
    hit = re.match(r"\s*If (.+?),? then the market resolves to Yes", rules, re.I)
    if hit:
        return hit.group(1).strip() + "?"
    return " — ".join(x for x in (str(m.get("title") or "").strip(),
                                  str(m.get("yes_sub_title") or "").strip()) if x)


def _kalshi_end(m) -> str | None:
    """The last day that still counts: "Before Jan 1, 2027" -> 2026-12-31 (close_time alone is an
    hour late on the autumn clock-change day: "Before Nov 1, 2026" closes 2026-11-01T04:59Z =
    00:59 EDT on the 1st). Without a "Before <date>" sub-title: close_time in US Eastern."""
    hit = re.match(r"\s*before\s+(.+)", str(m.get("yes_sub_title") or ""), re.I)
    day = ic.date(hit.group(1)) if hit else None
    if day:
        return (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    return et_day(m.get("close_time"))


def _kalshi_rule(m) -> str:
    text = f"{m.get('rules_primary') or ''} {m.get('title') or ''}".lower()
    if not re.search(r"confirm|announc", text) and \
            re.search(r"begins? trading|first trade|open for trading|lists? (its shares )?on", text):
        return "first trade"
    return "confirmation"


def parse_kalshi_markets(payload, series, stats=None) -> list[dict]:
    """One /markets?series_ticker= reply -> thinned odds rows (active markets with a real book)."""
    markets = payload.get("markets") if isinstance(payload, dict) else None
    if not isinstance(markets, list):
        _note(stats, "errors", f"kalshi {series}: no markets list")
        return []
    if isinstance(payload, dict) and payload.get("cursor"):
        _note(stats, "kalshi_more_pages", series)
    rows = []
    for m in markets:
        if not isinstance(m, dict):
            _tally(stats, "kalshi_markets_skipped", "malformed")
            continue
        if str(m.get("status") or "").lower() not in ("active", "open") or m.get("result"):
            _tally(stats, "kalshi_markets_skipped", "not active")
            continue
        prob = kalshi_mid(m.get("yes_bid_dollars"), m.get("yes_ask_dollars"))
        if prob is None:
            _tally(stats, "kalshi_markets_skipped", "no usable book")
            continue
        vol, face = _f(m.get("volume_fp")), _f(m.get("notional_value_dollars"))
        if pm_negated(_kalshi_question(m), m.get("title"), m.get("yes_sub_title")):
            _bump(stats, "kalshi_not_ipo_dropped")              # its Yes is the chance of NO listing
            continue
        rows.append({"venue": "KAL", "question": _kalshi_question(m), "prob": prob,
                     "vol_usd": round(vol * (face if face else 1.0), 2) if vol is not None else None,
                     "end": _kalshi_end(m), "rule": _kalshi_rule(m),
                     "url": f"https://kalshi.com/markets/{str(series).lower()}"})
    return select_rungs(rows, stats=stats)


# ---------------------------------------------------------------------------- assemble
def assemble(hl_venues, pm, kalshi_odds, seeds=SEEDS) -> list[dict]:
    """Spec-§5 pre_ipo entries in seed order (listed seeds and empty companies left out), then
    the "Largest IPO of <year>" odds-only entry. Venues by open interest; odds: Polymarket ladder,
    Kalshi ladder, then Polymarket's offer-valuation rows."""
    pm = pm or {}

    def positive(rows):                         # last line of defence: no "will NOT IPO" row, any venue
        return [o for o in rows or [] if not (isinstance(o, dict) and pm_negated(o.get("question")))]

    by_company: dict[str, list] = {}
    for company, venue in hl_venues or []:
        by_company.setdefault(company, []).append(venue)
    out = []
    for seed in seeds:
        if seed.get("listed"):
            continue
        company = seed["company"]
        entry = {"company": company, "anchor": _anchor(seed),
                 "venues": sorted(by_company.get(company) or [], key=lambda v: -(v.get("oi_usd") or 0.0)),
                 "odds": positive(list((pm.get("odds") or {}).get(company) or [])
                                  + list((kalshi_odds or {}).get(company) or [])
                                  + list((pm.get("extra") or {}).get(company) or [])),
                 "brackets": list((pm.get("brackets") or {}).get(company) or [])}
        if entry["venues"] or entry["odds"] or entry["brackets"]:
            out.append(entry)
    if pm.get("largest"):
        largest = dict(pm["largest"], odds=positive(pm["largest"].get("odds")))
        if largest["odds"]:
            out.append(largest)
    return out


# ---------------------------------------------------------------------------- I/O
def _shrink_raw(key, obj):
    """Replace today's raw archive copy (spec §7 layout) with a slimmed JSON; best effort."""
    p = ic.RAW_DIR / RAW / dt.date.today().strftime("%Y%m%d") / f"{key}.json"
    try:
        if p.exists():
            ic.atomic_write_json(p, obj)
    except OSError as e:
        print(f"  ! pre-ipo raw shrink failed for {p}: {e}", file=sys.stderr)


def fetch_hyperliquid(http) -> tuple[list, str | None]:
    r = http.post_json(HL_URL, {"type": "perpDexs"}, cache=(RAW, "hl_perpDexs", "json"))
    dexs = r.json(default=None) if r.ok else None
    if not isinstance(dexs, list):
        dexs = None
        _note(STATS, "errors", f"hyperliquid perpDexs: HTTP {r.status} — scanning the default dexes")
    scan = hl_dexes_to_scan(dexs, SEEDS, STATS)
    STATS["hl_dexes_scanned"] = scan
    venues, got, asof = [], 0, None
    for dex in scan:
        try:
            r = http.post_json(HL_URL, {"type": "metaAndAssetCtxs", "dex": dex},
                               cache=(RAW, f"hl_meta_{dex}", "json"))
        except ic.IpoFetchError as e:
            _note(STATS, "errors", f"hyperliquid {dex}: {e}")
            continue
        payload = r.json(default=None) if r.ok else None
        if payload is None:
            _note(STATS, "errors", f"hyperliquid {dex}: HTTP {r.status}")
            continue
        got += 1
        asof = r.fetched_at
        venues.extend(parse_hl_meta(payload, dex, r.fetched_at, SEEDS, STATS))
    if not got:
        raise ic.IpoFetchError("hyperliquid: no dex context could be read")
    return venues, asof


def fetch_polymarket(http) -> tuple[dict, str | None]:
    r = http.get(PM_URL, headers={"Accept": "application/json"}, timeout=40,
                 cache=(RAW, "pm_events_ipo", "json"))
    events = r.json(default=None) if r.ok else None
    if not isinstance(events, list):
        raise ic.IpoFetchError(f"polymarket: HTTP {r.status}, no event list")
    if not r.from_cache:
        _shrink_raw("pm_events_ipo", slim_pm_events(events))
    return parse_pm_events(events, SEEDS, STATS), r.fetched_at


def fetch_kalshi(http) -> tuple[dict, str | None]:
    series = [(s["company"], s["kalshi"]) for s in SEEDS
              if s.get("kalshi") and not s.get("listed")][:KALSHI_MAX_SERIES]
    odds, got, asof, down = {}, 0, None, 0
    for company, ticker in series:
        try:
            r = http.get(KALSHI_URL, params={"series_ticker": ticker},
                         headers={"Accept": "application/json"}, cache=(RAW, f"kalshi_{ticker}", "json"))
        except ic.IpoFetchError as e:
            _note(STATS, "errors", f"kalshi {ticker}: {e}")
            down += 1
            if down >= 2 and not got:       # the host is down: do not burn four more timeouts
                break
            continue
        payload = r.json(default=None) if r.ok else None
        if payload is None:
            _note(STATS, "errors", f"kalshi {ticker}: HTTP {r.status}")
            continue
        got += 1
        asof = r.fetched_at
        rows = parse_kalshi_markets(payload, ticker, STATS)
        if rows:
            odds[company] = rows
    STATS["kalshi_series_read"], STATS["kalshi_series_seeded"] = got, len(series)
    if not got:
        raise ic.IpoFetchError("kalshi: no series could be read")
    return odds, asof


def fetch(http, today) -> dict:
    """Spec §7 contract for the pre-IPO lane: {"pre_ipo": [ENTRY…]} (+ "sources", "stats")."""
    STATS.clear()
    today = ic.today_str(today)
    subs = {s["id"]: dict(s, fetched_at=None, status="failed", rows=0, error=None) for s in SUB_SOURCES}
    parts = {}
    for sid, fn in (("hyperliquid", fetch_hyperliquid), ("polymarket", fetch_polymarket),
                    ("kalshi", fetch_kalshi)):
        try:
            parts[sid], subs[sid]["fetched_at"] = fn(http)
            subs[sid]["status"] = "ok"
        except Exception as e:  # noqa: BLE001 — the three hosts fail independently
            subs[sid]["error"] = f"{type(e).__name__}: {e}"
            _note(STATS, "errors", f"{sid}: {subs[sid]['error']}")
    if not parts:
        raise ic.IpoFetchError("pre-IPO watch: all three venues failed — "
                               + "; ".join(f"{k}: {v['error']}" for k, v in subs.items()))
    entries = assemble(parts.get("hyperliquid"), parts.get("polymarket"), parts.get("kalshi"), SEEDS)
    subs["hyperliquid"]["rows"] = sum(len(e["venues"]) for e in entries)
    subs["polymarket"]["rows"] = sum(1 for e in entries for o in e["odds"] if o["venue"] == "PM") \
        + sum(len(e["brackets"]) for e in entries)
    subs["kalshi"]["rows"] = sum(1 for e in entries for o in e["odds"] if o["venue"] == "KAL")
    got, seeded = STATS.get("kalshi_series_read"), STATS.get("kalshi_series_seeded")
    if subs["kalshi"]["status"] == "ok" and got is not None and seeded and got < seeded:
        # said in the Sources footer: a name whose series was not read has no Kalshi odds tonight
        subs["kalshi"]["run_note"] = f"{got} of {seeded} series read tonight"
    dropped = STATS.get("pm_not_ipo_dropped")
    if subs["polymarket"]["status"] == "ok" and dropped:
        # said in the Sources footer (fetch_ipo carries run_note): what the odds ladder leaves out
        subs["polymarket"]["run_note"] = (f"{dropped} 'will not IPO by' market{'s' if dropped != 1 else ''} "
                                          "left out of the odds (their Yes is the chance of no listing)")
    STATS["entries"] = len(entries)
    if entries and not getattr(http, "offline", False):
        try:
            ic.append_history(SOURCE["id"], {"pre_ipo": entries}, day=today)
        except OSError as e:
            _note(STATS, "errors", f"history: {e}")
    return {"pre_ipo": entries, "sources": list(subs.values()), "stats": dict(STATS)}


if __name__ == "__main__":
    if "--data-dir" in sys.argv:
        ic.set_data_dir(sys.argv[sys.argv.index("--data-dir") + 1])
    _http = ic.Http(offline="--offline" in sys.argv, verbose="-v" in sys.argv)
    _out = fetch(_http, ic.today_str())
    _n = _out["pre_ipo"]
    print(f"{SOURCE['id']}: {len(_n)} pre_ipo entries, {_http.n_requests} requests; "
          + "; ".join(f"{s['id']} {s['status']} {s['rows']}" for s in _out["sources"]))
    print("stats=" + json.dumps(_out["stats"], ensure_ascii=False))
    if _n:
        print(json.dumps(_n[0], ensure_ascii=False, indent=1))
