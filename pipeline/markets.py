"""Per-market registry for the ▦ Fundamentals and ◆ Capital layers.

WHY THIS FILE EXISTS: both layers were written for one market and hardcoded four
US constants — the risk-free rate (^TNX), the equity risk premium (5%), the
terminal growth bar (4%) and the tax rate inside roic_net() (21%). None of those
four survive a border crossing. An INR cash flow discounted at the UST yield is
wrong by ~2pp before any company-specific input is read, and a 21% tax rate
overstates NOPAT — and therefore ROIC — for every Japanese, Korean and Canadian
name on the tape while understating it for Hong Kong.

So the constants become a table keyed by the SAME `region` string universe.csv
uses, and both fetchers read the table instead of a module-level float.

WHAT IS DELIBERATELY *NOT* HERE: the universe-building rules (exchange filters,
is_primary traps, preferred-share infixes) already live in
fetch_intl_universe.MARKETS and are not duplicated. The `exchanges` field below
exists only to keep the SCAN PAYLOAD small and the sector-percentile pool free of
duplicate listings — the authoritative dedupe is still the join against
universe.csv, exactly as fetch_us_fundamentals.sector_map() does it today.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

RF_CACHE = config.DATA_DIR / "sovereign_yields.json"
RF_MAX_AGE_DAYS = 7          # beyond this the cache is stale, not a fallback

# --- the table ------------------------------------------------------------
# region            : the string universe.csv writes in its `region` column.
# scan              : TradingView scanner endpoint slug.
# ccy               : listing currency, for common.usd_divisor().
# suffixes          : universe.csv symbol suffixes that belong to this market.
# exchanges         : scan filter; None = no filter (market slug is enough).
# rf_sym            : TradingView sovereign 10Y. All seven verified live 2026-08-23.
# erp               : equity risk premium. See ERP block below.
# tax               : statutory marginal corporate rate used for NOPAT.
#
# TAX RATES are the STATUTORY MARGINAL rate, not an effective rate, because
# NOPAT = EBIT x (1 - t) asks what the next dollar of operating profit is taxed
# at. Effective rates embed one-off credits and prior-year settlements that do
# not recur, which is precisely what a perpetuity must not capitalise.
MARKETS = {
    "US": {
        "region": "US", "scan": "america", "ccy": "USD", "suffixes": [""],
        "exchanges": ["NASDAQ", "NYSE", "AMEX", "CBOE", "OTC"],
        "rf_sym": "TVC:US10Y", "erp": 0.0500, "tax": 0.210,
        "tax_note": "21% federal; state tax is not added because it is deductible "
                    "and varies 0-11.5% by domicile, which the scanner does not serve",
    },
    "India": {
        "region": "India", "scan": "india", "ccy": "INR", "suffixes": [".NS", ".BO"],
        "exchanges": ["NSE"],          # BSE re-lists NSE names almost 1:1
        "rf_sym": "TVC:IN10Y", "erp": 0.0720, "tax": 0.2517,
        "tax_note": "22% new-regime base + 10% surcharge + 4% cess = 25.17%",
    },
    "Japan": {
        "region": "Japan", "scan": "japan", "ccy": "JPY", "suffixes": [".T"],
        "exchanges": ["TSE"],          # NAG/FSE/SAP carry duplicate TSE listings
        "rf_sym": "TVC:JP10Y", "erp": 0.0568, "tax": 0.3062,
        "tax_note": "national + local enterprise + inhabitants, Tokyo basis",
    },
    "Korea": {
        "region": "Korea", "scan": "korea", "ccy": "KRW", "suffixes": [".KS", ".KQ"],
        "exchanges": None,
        "rf_sym": "TVC:KR10Y", "erp": 0.0538, "tax": 0.2640,
        "tax_note": "24% top national rate + 10% local income surtax",
    },
    "Hong Kong": {
        "region": "Hong Kong", "scan": "hongkong", "ccy": "HKD", "suffixes": [".HK"],
        "exchanges": None,
        "rf_sym": "TVC:HK10Y", "erp": 0.0547, "tax": 0.1650,
        "tax_note": "16.5% profits tax; the two-tier 8.25% band is immaterial at this cap floor",
    },
    "Taiwan": {
        "region": "Taiwan", "scan": "taiwan", "ccy": "TWD", "suffixes": [".TW", ".TWO"],
        "exchanges": None,
        "rf_sym": "TVC:TW10Y", "erp": 0.0547, "tax": 0.2000,
        "tax_note": "20% profit-seeking enterprise income tax",
    },
    "Canada": {
        "region": "Canada", "scan": "canada", "ccy": "CAD", "suffixes": [".TO", ".V"],
        "exchanges": ["TSX", "TSXV"],  # NEO re-lists TSX names ~1:1
        "rf_sym": "TVC:CA10Y", "erp": 0.0500, "tax": 0.2650,
        "tax_note": "15% federal + ~11.5% provincial average",
    },
    "Singapore": {
        "region": "Singapore", "scan": "singapore", "ccy": "SGD", "suffixes": [".SI"],
        "exchanges": None,
        "rf_sym": "TVC:SG10Y", "erp": 0.0500, "tax": 0.1700,
        "tax_note": "17% headline; partial exemptions ignored at this cap floor",
    },
    # --- Europe, added 2026-08-30 -------------------------------------------
    # Chosen on MEASURED liquidity, not index fame: primary listings above the
    # same $300M floor clear $9.0bn/day in London, $4.3bn Frankfurt, $4.1bn Paris
    # and $3.0bn Zurich, which puts the UK in the India/Canada tier and the other
    # three at roughly 2-3x Singapore. Everything else in Europe (Italy, Spain,
    # Sweden, the Nordics, Poland, Austria, the small Euronext books) sits at or
    # below Singapore's usefulness threshold and is deliberately left out.
    # TURKEY IS DELIBERATELY EXCLUDED despite $4.6bn/day: its 10-year is 31.9%,
    # outside the 0.1-25.0 sanity band in refresh() below, so the risk-free fetch
    # would fall through to the US rate and silently poison every Turkish WACC.
    "UK": {
        # LSE QUOTES IN PENCE. TradingView serves `close` as GBX while
        # market_cap_basic is in POUNDS, so the two need DIFFERENT divisors —
        # see common.usd_divisor(), which special-cases the .L suffix. Getting
        # this wrong overstates London's dollar volume by exactly 100x.
        "region": "UK", "scan": "uk", "ccy": "GBP", "suffixes": [".L"],
        "exchanges": ["LSE"],          # LSIN is the international order book
        # `close` arrives in pence; divide by this to reach the major unit that
        # every per-share figure (consensus EPS, book value) is reported in.
        # Only fields DERIVED from close need it — TradingView's own served
        # ratios (P/E, P/B, EV/S, FCF yield) are already consistent.
        "minor_unit": 100.0,
        "rf_sym": "TVC:GB10Y", "erp": 0.0547, "tax": 0.2500,
        "tax_note": "25% main rate since April 2023; the 19% small-profits band "
                    "is immaterial at this cap floor",
    },
    "Germany": {
        "region": "Germany", "scan": "germany", "ccy": "EUR", "suffixes": [".DE"],
        # XETR only: GETTEX/LS/LSX/FWB/SWB/DUS re-list the same companies, and
        # without this filter the scan returns 6,000 rows for ~210 real names.
        "exchanges": ["XETR"],
        "rf_sym": "TVC:DE10Y", "erp": 0.0500, "tax": 0.2990,
        "tax_note": "15% corporate + 5.5% solidarity surcharge on it + ~14% "
                    "municipal trade tax (Gewerbesteuer), national average",
    },
    "France": {
        "region": "France", "scan": "france", "ccy": "EUR", "suffixes": [".PA"],
        "exchanges": ["EURONEXT"],
        "rf_sym": "TVC:FR10Y", "erp": 0.0547, "tax": 0.2583,
        "tax_note": "25% standard rate + 3.3% social contribution on the tax due",
    },
    "Switzerland": {
        "region": "Switzerland", "scan": "switzerland", "ccy": "CHF",
        "suffixes": [".SW"],
        "exchanges": ["SIX"],          # BX Swiss re-lists SIX names
        "rf_sym": "TVC:CH10Y", "erp": 0.0500, "tax": 0.1970,
        "tax_note": "8.5% federal on after-tax profit plus cantonal/communal; "
                    "~19.7% is the effective combined average across cantons",
    },
    # --- Europe phase 2, added 2026-08-30 -----------------------------------
    # The next four by measured turnover after the first wave: Italy $2.5bn/day,
    # Netherlands $2.3bn, Spain $1.4bn, Sweden $1.4bn. Amsterdam is the small
    # one by NAME COUNT (64 above the floor) and the dense one by liquidity —
    # its median name trades $6.7M/day, the highest of any European market here,
    # because the book is ASML, Shell, Unilever, ING, Adyen and Prosus rather
    # than a long tail. Sweden is the mirror image: 233 names, median $1.7M.
    "Netherlands": {
        "region": "Netherlands", "scan": "netherlands", "ccy": "EUR",
        "suffixes": [".AS"], "exchanges": ["EURONEXT"],
        "rf_sym": "TVC:NL10Y", "erp": 0.0500, "tax": 0.2580,
        "tax_note": "25.8% headline; the 19% band on the first EUR 200k is "
                    "immaterial at this cap floor",
    },
    "Italy": {
        "region": "Italy", "scan": "italy", "ccy": "EUR",
        "suffixes": [".MI"], "exchanges": ["MIL"],   # EUROTLX re-lists MIL names
        "rf_sym": "TVC:IT10Y", "erp": 0.0672, "tax": 0.2790,
        "tax_note": "24% IRES + 3.9% IRAP regional production tax",
    },
    "Spain": {
        "region": "Spain", "scan": "spain", "ccy": "EUR",
        "suffixes": [".MC"], "exchanges": ["BME"],
        "rf_sym": "TVC:ES10Y", "erp": 0.0599, "tax": 0.2500,
        "tax_note": "25% general rate",
    },
    "Sweden": {
        "region": "Sweden", "scan": "sweden", "ccy": "SEK",
        "suffixes": [".ST"], "exchanges": ["OMXSTO"],  # NGM is a separate junior book
        "rf_sym": "TVC:SE10Y", "erp": 0.0500, "tax": 0.2060,
        "tax_note": "20.6% corporate income tax",
    },
    # --- Europe phase 3, added 2026-08-30 -----------------------------------
    # The Nordic tail plus Poland. These are SMALL TAPES — $0.5-0.8bn/day each
    # against Singapore's $1.6bn — but that understates them, because the useful
    # measure per name is the median, and Denmark's is $3.8M/day against
    # Singapore's $0.5M. Copenhagen is 58 tradeable names, not a broad market.
    # Read their country rows with the name count in view: a median over 60 names
    # is a different statistic from one over 3,500, which is why the board prints
    # the count beside every row.
    "Denmark": {
        "region": "Denmark", "scan": "denmark", "ccy": "DKK",
        "suffixes": [".CO"], "exchanges": ["OMXCOP"],
        "rf_sym": "TVC:DK10Y", "erp": 0.0500, "tax": 0.2200,
        "tax_note": "22% corporate income tax",
    },
    "Norway": {
        "region": "Norway", "scan": "norway", "ccy": "NOK",
        "suffixes": [".OL"], "exchanges": ["OSL"],
        "rf_sym": "TVC:NO10Y", "erp": 0.0500, "tax": 0.2200,
        "tax_note": "22% general rate. NOTE: upstream petroleum is taxed at 78% "
                    "(22% + 56% special), so Equinor, Aker BP and Vaar are "
                    "materially over-stated on NOPAT and therefore on ROIC here — "
                    "the registry carries ONE statutory rate per market and an "
                    "industry-specific regime is outside what it can express",
    },
    "Poland": {
        "region": "Poland", "scan": "poland", "ccy": "PLN",
        "suffixes": [".WA"], "exchanges": ["GPW"],   # NewConnect is the junior book
        "rf_sym": "TVC:PL10Y", "erp": 0.0579, "tax": 0.1900,
        "tax_note": "19% corporate income tax",
    },
    "Finland": {
        "region": "Finland", "scan": "finland", "ccy": "EUR",
        "suffixes": [".HE"], "exchanges": ["OMXHEX"],
        "rf_sym": "TVC:FI10Y", "erp": 0.0530, "tax": 0.2000,
        "tax_note": "20% corporate income tax",
    },
    # --- Australia, added 2026-09-07 ----------------------------------------
    # 344 primary ASX listings clear the same USD 300M floor the other twenty
    # are cut at. RANKED HONESTLY against the built tape (20-day averages out of
    # rotation.json, 2026-09-07, not the scanner's 10-day figure), Australia is
    # NINTH of twenty-one by turnover at USD 5.68bn/day:
    #
    #   US 659.9 · Japan 55.9 · Taiwan 34.1 · Hong Kong 23.9 · Korea 19.5 ·
    #   Canada 12.2 · India 10.7 · UK 8.6 · >> AUSTRALIA 5.7 << · Germany 4.4 ·
    #   France 4.3 · Switzerland 3.1 · Italy 2.6 · Netherlands 2.3 · rest <1.6
    #
    # So it is NOT a top-tier tape — Asia and Canada all trade more — but it is
    # the largest market that was still missing, it beats every market in
    # continental Europe, and among non-Asian markets outside the US only London
    # is bigger. What actually earns it a place is DEPTH rather than size: its
    # median name trades USD 4.99M/day, fifth of twenty-one (behind only the US
    # 28.6, Amsterdam 6.8, Taiwan 5.4 and Korea 5.2) and ahead of Japan's 4.63.
    # 105 of the 339 clear USD 10M/day and 31 clear USD 50M. Unlike the Nordic
    # entries this market does not need its name count read beside its median.
    # The tape itself is the cleanest of the twenty-one. ONE exchange (ASX),
    # ONE currency (AUD), 1,628 stock rows of which 1,581 are is_primary, zero
    # unmapped industries and not one non-alphanumeric ticker — so none of the
    # traps the other markets needed code for apply here: no pence unit (ASX
    # quotes in dollars, TLS at 4.79 is A$4.79), no share-class underscore like
    # the Nordics, no dotted preferred series like Canada, no "&"/"-" encoding
    # like the NSE.
    # primary_only IS load-bearing, and drops exactly the right 47 lines: the
    # CDI counters (BHPCD), the Australian leg of DLC structures whose primary
    # is elsewhere (RIO — the LSE line comes in under UK), and the seven New
    # Zealand companies cross-listed on the ASX (FPH, IFT, AIA, MEZ, MCY, CEN),
    # which are NZX-primary and belong to a market this platform does not carry.
    "Australia": {
        "region": "Australia", "scan": "australia", "ccy": "AUD",
        "suffixes": [".AX"], "exchanges": ["ASX"],
        "rf_sym": "TVC:AU10Y", "erp": 0.0500, "tax": 0.3000,
        "tax_note": "30% company tax rate; the 25% base-rate-entity band applies "
                    "only below AUD 50M turnover and is immaterial at this cap "
                    "floor. NOTE: Australia's dividend imputation system refunds "
                    "this tax to resident shareholders, so an after-tax cash flow "
                    "discounted here is the FOREIGN investor's, which is the right "
                    "basis for a cross-border board but understates the value an "
                    "Australian holder receives",
    },
    # --- China A-shares, added 2026-09-07 ------------------------------------
    # THE LARGEST GAP ON THE TAPE BY A WIDE MARGIN: 4,925 CNY-quoted primary
    # listings above the USD 300M floor, turning over USD 289bn/day — more than
    # Japan, Taiwan, Hong Kong, Korea, Canada, India, the UK and Australia
    # COMBINED, and second only to the US. It alone moves world-cap coverage
    # from 80.0% to 91.9%. Median name trades USD 20.5M/day, second only to the
    # US among all 22 markets.
    #
    # ccy IS LOAD-BEARING AND IS NOT BELT-AND-BRACES HERE. The scan returns 71
    # B-SHARE lines: SSE 900xxx quoted in USD and SZSE 200xxx/201xxx quoted in
    # HKD. Those are a second counter on the SAME company — the Hong Kong
    # dual-counter problem in a different dress — and they carry the parent's
    # market cap, so without this filter Shanghai Volkswagen-style names are
    # counted twice in every sector aggregate and every country total.
    # primary_only catches most of them; the currency filter is what makes it
    # deterministic.
    #
    # TERMINAL BAR HITS THE FLOOR. China's 10-year is 1.68%, so rf - 0.70pp =
    # 0.98% falls below TERMINAL_FLOOR and every Chinese name is capped at the
    # 1.00% floor rather than a market-implied bar. That is the intended
    # behaviour of the floor, but it means China's reverse-DCF is the one market
    # where the terminal growth ceiling is an ASSUMPTION rather than a
    # market-priced number — read its Perp-g-vs-bar column with that in mind.
    "China": {
        "region": "China", "scan": "china", "ccy": "CNY",
        "suffixes": [".SS", ".SZ"], "exchanges": ["SSE", "SZSE"],
        "rf_sym": "TVC:CN10Y", "erp": 0.0568, "tax": 0.2500,
        "tax_note": "25% standard Enterprise Income Tax. The 15% High/New "
                    "Technology Enterprise rate and the 20% small-profit rate "
                    "are real and widely used, so NOPAT is understated for the "
                    "tech names that hold HNTE status — one statutory rate per "
                    "market is what this registry can express",
    },
}

# --- EQUITY RISK PREMIUM --------------------------------------------------
# Damodaran convention: ERP = mature-market ERP + country risk premium, where the
# CRP is the sovereign rating's default spread. The mature-market number is the
# 5.00% this project already used for the US and described as "the low end of the
# 5-6% band"; keeping it means the US answer does not move.
#
# CRP by Moody's sovereign rating, applied at a 1.0x multiplier (Damodaran scales
# by relative equity/bond vol, typically 1.0-1.5x; the multiplier is deliberately
# NOT applied because the vol ratio is itself a noisy estimate and 1.0x is the
# conservative end):
#     Aaa  US, Canada        +0.00   ->  5.00%
#     Aa2  Korea             +0.38   ->  5.38%
#     Aa3  Hong Kong, Taiwan +0.47   ->  5.47%
#     A1   Japan             +0.68   ->  5.68%
#     Baa3 India             +2.20   ->  7.20%
# Europe phase 2 (2026-08-30):
#     Aaa  Netherlands, Sweden   +0.00   ->  5.00%
#     A3   Spain                 +0.99   ->  5.99%
#     Baa2 Italy                 +1.72   ->  6.72%
# Europe phase 3 (2026-08-30):
#     Aaa  Denmark, Norway       +0.00   ->  5.00%
#     Aa1  Finland               +0.30   ->  5.30%
#     A2   Poland                +0.79   ->  5.79%
# China (2026-09-07):
#     A1   China                 +0.68   ->  5.68%
# Australia (2026-09-07):
#     Aaa  Australia             +0.00   ->  5.00%
# Spain's and Italy's notches are the least certain entries in this table — both
# have been on upgrade paths — so they are worth re-checking on a ratings action.
# The market cross-checks them: against the German 10-year at 3.29%, Spain trades
# +45bp and Italy +82bp, which is the same ordering these premia imply. Both are
# env-overridable (ERP_SPAIN=0.062 etc.) like every other market here.
# These move once or twice a year on a ratings action, so unlike the risk-free
# rate they are a constant here rather than a live fetch. Env-overridable per
# market: ERP_INDIA=0.075 etc.

# --- TERMINAL GROWTH BAR --------------------------------------------------
# The US bar was hand-set to 4.00% and justified in fetch_valuation.py off LIVE
# nominal GDP: real +2.1% + CPI +3.4% = 5.5% nominal, less a ~1.5pp haircut.
# Reading that rule per market from the live economics feed was tried first and
# REJECTED on measurement (TradingView ECONOMICS:*GDPYY / *IRYY, 2026-08-23):
#
#     US 5.5% nominal -> 4.0   (reproduces the hand-set bar exactly)
#     Taiwan 15.5%    -> 14.0  (real GDP +12.9% -- the AI capex cycle)
#     India 12.3%     -> 10.8  (above India's own 6.85% risk-free rate)
#     Canada 2.9%     -> 1.4   (real GDP -0.1% -- one weak quarter)
#
# A spot year-on-year print is a CYCLICAL number and a terminal growth rate is a
# STRUCTURAL one. Taiwan's semiconductor cycle is not a perpetuity, and neither
# is one soft Canadian quarter.
#
# The sovereign 10-year is the better anchor for exactly the horizon a terminal
# value needs: it is market-priced, forward-looking over ten years, embeds both
# expected inflation and expected real growth, and updates without a quarterly
# revision. It also enforces the constraint that matters arithmetically -- a
# perpetuity growing faster than the risk-free rate implies a company that
# eventually exceeds its own economy, and drives WACC - g toward zero.
#
# So: bar = rf - 0.70pp, floored at 1.00%. THE VALIDATION is the US: that rule
# returns 4.04% against the 4.00% the nominal-GDP route arrived at independently,
# on the only market where this project had already thought the answer through.
TERMINAL_SPREAD = float(os.environ.get("TERMINAL_SPREAD", "0.0070"))
TERMINAL_FLOOR = float(os.environ.get("TERMINAL_FLOOR", "0.0100"))

# Fallbacks, used ONLY when the live sovereign fetch fails outright. Captured
# 2026-08-23. A WACC standing on a silently stale risk-free rate is wrong in a
# way nobody notices, so every consumer logs which basis it used.
RF_FALLBACK = {
    "US": 0.04736, "India": 0.06846, "Japan": 0.02884, "Korea": 0.04414,
    "Hong Kong": 0.03587, "Taiwan": 0.01900, "Canada": 0.03763,
    "Singapore": 0.02500,
    # Australia, captured live 2026-09-07 (TVC:AU10Y). Australia is the only
    # market here that serves ALL SEVEN tenors 1Y-30Y, so its curve columns are
    # complete where most of the twenty have gaps.
    "Australia": 0.05201,
    "China": 0.01680,
}

_SUFFIX_TO_MARKET = {s: k for k, m in MARKETS.items() for s in m["suffixes"] if s}


def market_of(symbol) -> str:
    """universe.csv symbol -> market key. Unsuffixed tickers are US.

    Longest suffix wins: ".TWO" must beat ".TW", and ".V" must not swallow a
    symbol merely ending in that letter — hence the leading-dot requirement.
    """
    s = str(symbol or "")
    for suf in sorted(_SUFFIX_TO_MARKET, key=len, reverse=True):
        if s.endswith(suf):
            return _SUFFIX_TO_MARKET[suf]
    return "US"


def erp(market: str) -> float:
    """Equity risk premium for a market, env-overridable."""
    env = os.environ.get(f"ERP_{market.upper().replace(' ', '_')}")
    if env:
        return float(env)
    return MARKETS.get(market, MARKETS["US"])["erp"]


def tax(market: str) -> float:
    """Statutory marginal corporate tax rate, env-overridable."""
    env = os.environ.get(f"TAX_{market.upper().replace(' ', '_')}")
    if env:
        return float(env)
    return MARKETS.get(market, MARKETS["US"])["tax"]


def terminal_bar(rf: float) -> float:
    """Perpetual nominal growth ceiling implied by a market's risk-free rate."""
    return max(TERMINAL_FLOOR, rf - TERMINAL_SPREAD)


# VENDOR BAD PRINTS (2026-09-25). TradingView re-pointed TVC:TW10Y on
# 2026-09-24: 1.92% through 09-23, then 3.34% / 3.40% — a +142bp overnight step
# that lifted Taiwan's terminal bar from 1.22% to 2.70% and moved every Taiwan
# WACC with it. The live (or cached) print is therefore checked against the
# stored daily history (data/macro_history.parquet) with yield_guard — the same
# rule the Macro tab, the Home lens and QA C17 use, so no two surfaces disagree
# about what a bad print is. A flagged 10Y is REPLACED by the last despiked
# close before the step (the captured constant above if the store has none),
# and the reason ships as valuation.json constants[market].rf_suspect so the
# Capital face can say so. The flag lasts yield_guard.WINDOW sessions: a level
# still standing after that is treated as the market's, not the vendor's.
def _guard_rf(market, sym, level, store, as_of):
    """(rf, info) for one market. `level` is a decimal; `info` is None when the
    print is clean, else the refused print, the held close and the sentence."""
    import pandas as pd
    import yield_guard as yg
    raw = store.get(sym)
    if raw is None or not len(raw):
        return level, None
    hist = yg.despike(raw)
    step = yg.recent_step(hist, live=level * 100, live_date=as_of)
    if not step:
        return level, None
    pre = hist if step.get("live") else hist[hist.index < pd.Timestamp(step["date"])]
    if len(pre):
        held, held_date = round(float(pre.iloc[-1]) / 100, 5), pre.index[-1].date().isoformat()
        tail = (f"the Capital face holds the last clean close, {held:.2%} on "
                f"{held_date}, instead of the vendor's {level:.2%}")
    else:
        held, held_date = RF_FALLBACK.get(market, RF_FALLBACK["US"]), "2026-08-23"
        tail = (f"the Capital face uses the captured {held:.2%} instead of the "
                f"vendor's {level:.2%}")
    return held, {"raw": level, "held_date": held_date, "step": step,
                  "note": yg.note(step, tail=tail)}


def rf_meta(info) -> dict:
    """The per-market fields fetch_valuation ships beside `rf` in constants:
    which tier the rate came from and, when yield_guard replaced a vendor bad
    print, the print it refused and why."""
    if not info:
        return {}
    out = {"rf_basis": info["basis"]}
    if info.get("guard"):
        g = info["guard"]
        out.update(rf_raw=g["raw"], rf_held_date=g["held_date"], rf_suspect=g["note"])
    return out


def risk_free(markets=None, verbose=True, detail=False):
    """{market: 10Y yield as a decimal} for every market, in ONE scanner call.

    Three tiers, and which one was used is always printed: live TradingView ->
    on-disk cache (if younger than RF_MAX_AGE_DAYS) -> the captured constants
    above. The cache exists because this is the one input that silently poisons
    every WACC on the tab if it goes missing, and a single transport blip
    should not swing a discount rate. A live or cached print yield_guard flags
    is then replaced by its last clean close (see _guard_rf) and its basis
    becomes "guarded".

    detail=True returns (rates, info) where info[market] = {"basis", "sym",
    "guard"}; rf_meta() turns one entry into the fields valuation.json ships.
    """
    want = list(markets or MARKETS)
    syms = {m: MARKETS[m]["rf_sym"] for m in want if m in MARKETS}
    out, basis = {}, {}

    live = {}
    try:
        import tv_source
        got = tv_source.scan(sorted(set(syms.values())), columns=["close"])
        for m, sym in syms.items():
            v = (got.get(sym) or {}).get("close")
            if v is not None and 0.1 < float(v) < 25.0:   # percent, sanity-banded
                live[m] = round(float(v) / 100, 5)
    except Exception as e:                                # noqa: BLE001
        if verbose:
            print(f"  ! sovereign 10Y fetch failed ({type(e).__name__}: {e})")

    cache, cache_date = {}, None
    if RF_CACHE.exists():
        try:
            blob = json.loads(RF_CACHE.read_text())
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(blob["as_of"])).days
            if age <= RF_MAX_AGE_DAYS:
                cache, cache_date = blob.get("rf", {}), blob["as_of"][:10]
        except Exception:                                 # noqa: BLE001
            pass

    for m in want:
        if m in live:
            out[m], basis[m] = live[m], "live"
        elif m in cache:
            out[m], basis[m] = float(cache[m]), "cache"
        else:
            out[m], basis[m] = RF_FALLBACK.get(m, RF_FALLBACK["US"]), "fallback"

    # The bad-print guard runs on live AND cached rates: the 2026-09-24 cache
    # itself carried Taiwan at 3.40%. A store that will not load leaves every
    # rate unguarded and says so — it never costs the tab its discount rates.
    guard = {}
    try:
        import macro_history
        store = macro_history.load_store()
    except Exception as e:                                # noqa: BLE001
        store = {}
        if verbose:
            print(f"  ! rf bad-print guard off — history store unreadable "
                  f"({type(e).__name__}: {e})")
    if store:
        today = datetime.now(timezone.utc).date().isoformat()
        for m in want:
            if basis[m] == "fallback" or m not in syms:
                continue
            rf, g = _guard_rf(m, syms[m], out[m], store,
                              today if basis[m] == "live" else cache_date)
            if g:
                out[m], basis[m], guard[m] = rf, "guarded", g

    if live:                       # only refresh the cache from a real fetch
        merged = dict(cache)       # ... and never with a print the guard refused
        merged.update({m: out[m] for m in live})
        try:
            RF_CACHE.write_text(json.dumps(
                {"as_of": datetime.now(timezone.utc).isoformat(), "rf": merged,
                 "guarded": {m: g["note"] for m, g in guard.items()}},
                indent=1))
        except Exception:                                 # noqa: BLE001
            pass

    if verbose:
        for m in want:
            print(f"  rf {m:<10s} {out[m]:6.2%}  terminal bar {terminal_bar(out[m]):5.2%}"
                  f"  ERP {erp(m):5.2%}  tax {tax(m):5.1%}  [{basis[m]}]")
            if m in guard:
                print(f"     ! {syms[m]}: {guard[m]['note']}")
    if detail:
        return out, {m: {"basis": basis[m], "sym": syms.get(m), "guard": guard.get(m)}
                     for m in want}
    return out


if __name__ == "__main__":
    risk_free()
