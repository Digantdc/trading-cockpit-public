"""Capital-structure, earnings-quality and market-implied-expectations layer.

THE THIRD FACE of the Sector Rotation tab. The momentum view answers "who is
moving"; the fundamentals view answers "is that backed by a business". Neither
answers the two questions this file exists for:

  1. WHAT IS THE MARKET ALREADY ASSUMING?  Not "what is it worth" — a forward
     DCF run across 3,500 names ranks the assumption generator, not the
     companies. Run backwards, price becomes an INPUT and the output is an
     expectation you can check against the company's own record.

  2. WHAT DOES CREDIT THINK?  Every other column on this dashboard is the equity
     tape's opinion. Cost of debt is a DIFFERENT set of participants, with
     better information about downside, pricing the same balance sheet. The
     signal is the marginal-vs-legacy SPREAD: how much more the market charges
     this company today than it has historically paid.

TWO SOURCES, deliberately split by what each is good at:

  * TradingView scanner — one call, whole US tape, current values. Everything
    that needs to be FRESH lives here (accruals, capex intensity, cash
    conversion, the reverse DCF inputs).
  * SEC XBRL `frames` — one call per concept per period returns EVERY filer at
    once (~2.6k), so the whole working-capital and cost-of-debt block costs ~15
    HTTP calls rather than 3,500. Free, official, no usage billing. Necessarily
    STALER (last completed fiscal year) — which is correct for these metrics;
    DSO and cost of debt are not intraday numbers.

WHY THE SEC HALF IS ANNUAL, NOT QUARTERLY: the marginal cost of debt needs
interest expense over two comparable windows and the debt balances that bracket
them. Annual periods align exactly with fiscal year-end balance dates, so no
interpolation is required. The 2026-08-21 probe of META derived 5.23% against a
known 5.75% coupon using interpolated mid-year debt, and that interpolation was
most of the 0.52pp error. Annual pairs remove it.

HONEST LIMITS, all measured rather than assumed:
  * Reverse DCF is undefined without positive free cash flow — 51% of the US
    tape (30% missing, 21% negative). Those rows are NULL, never estimated.
  * When the explicit forecast contributes little of enterprise value, the
    reverse DCF collapses into "solve for the terminal number". META: the
    seven-year explicit period is 9% of EV. `fdep` exposes this per row and
    anything under FDEP_FLOOR is marked low-confidence rather than shown clean.
  * Cost of debt is meaningless where borrowing IS the business (banks) or where
    there is barely any debt. Both are masked, not displayed as noise.
  * SNAPSHOT, like fundamentals.json. Nothing here can be backtested from this
    source.

Outputs web/data/valuation.json — same shape as fundamentals.json so the tab
merges it the identical way.
"""
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
import gzip
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", message="All-NaN slice encountered")
warnings.filterwarnings("ignore", message="Mean of empty slice")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import markets
import share_classes
from fetch_fundamentals import (MIN_MCAP, MIN_SCAN_ROWS, MIN_SECTOR_N,
                                market_floor_usd,
                                _local_per_usd, joins, norm_us, roic_net,
                                income_statement, income_statement_cols,
                                fresh_cap, CAP_LAG)

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                           # noqa: BLE001
    CTX = ssl.create_default_context()

# --- MULTI-MARKET (2026-08-23) -------------------------------------------
# This face went from the US tape to all eight markets the dashboard tracks.
# THE SEC HALF DOES NOT TRAVEL: there is no non-US equivalent of XBRL `frames`,
# so stock compensation and the MARGINAL-vs-legacy cost-of-debt spread remain
# US-only columns and are null elsewhere rather than approximated.
#
# What DOES travel is the effective cost of debt, and it was validated rather
# than assumed. TradingView serves `effective_interest_rate_on_debt_fy` on every
# market at 93-98% fill. Measured against this file's own SEC-derived cod_eff
# across 1,221 paired US names on 2026-08-23: median difference +0.12pp, IQR
# -0.39 to +0.68pp, and the bias held between +0.05 and +0.24pp under EVERY one
# of the five SEC interest tags. Close enough to stand alone where nothing else
# exists — and NOT close enough to replace a calibrated series, so the US keeps
# its SEC basis and `cod_basis` still says which one each row used.
#
# DSO and DIO travel the same way: TradingView serves receivables_turnover_fy
# and invent_turnover_fy (81-95% outside the US), and days = 365 / turnover.
SCAN_URL = "https://scanner.tradingview.com/america/scan"   # US, legacy default
# SEC REQUIRES A CONTACT ADDRESS IN THE USER-AGENT and began ENFORCING it —
# as of 2026-08-24 the bare "sp500-dashboard/1.0" returns HTTP 403 on every
# endpoint, and so does a browser UA. Only a string carrying an email is served.
# Deliberately NOT hardcoded: set SEC_CONTACT to your address to switch the SEC
# half back on, e.g.  export SEC_CONTACT="you@example.com".
# Without it the US falls back to TradingView's effective interest rate — the
# same source every other market uses — and only the MARGINAL-vs-legacy cost of
# debt and the two SBC columns go dark. See sec_block()'s failure path.
SEC_CONTACT = os.environ.get("SEC_CONTACT", "").strip()
SEC_UA = f"sp500-dashboard/1.0 ({SEC_CONTACT})" if SEC_CONTACT else "sp500-dashboard/1.0"
OUT = Path(os.environ.get("VALUATION_OUT",
                          str(config.WEB_DATA_DIR / "valuation.json")))
CACHE = config.DATA_DIR / "sec_frames_cache.json"

# --- run-time budgets (2026-09-05) ---------------------------------------
# WHY A CLOCK AND NOT JUST A TIMEOUT. On 2026-09-04 this stage ran 21,789s —
# 97.9% of that nightly — while the same script wrote the same 10,621 names in
# 249s before and after it. Profiling cleared the code (derive() is 4.3s and
# scales linearly), so it was a network stall, and this project has three older
# nightlies of 120, 197 and 485 minutes with the same shape. common.with_deadline
# now bounds each individual call, but a bound on one call is not a bound on the
# run: 20 markets x a 4-attempt ladder still has no ceiling of its own.
#
# SIZING, against the retry ladder these must sit ABOVE rather than cut into:
#   Per market — a THROTTLED reply is a fast HTTP 200 with an empty data array
#   (see scan()), so the throttle path is dominated by its 15/30/45s backoff
#   sleeps and not by the calls: ~120s for a market that retries all four times
#   and then succeeds. 300s is 2.5x that, so this cannot pre-empt a ladder that
#   was going to work — it bites only when the calls stop returning at all.
#   Whole loop — the cron logs put a healthy stage at 70-307s, but a full
#   20-market run measured here on 2026-09-05 took 475s with zero retries (152s
#   of it is the mandatory 8s inter-market throttle sleep, which is a floor no
#   run beats). 1800s is 3.8x that measured worst case and still leaves room for
#   several markets to walk their whole ~120s backoff ladder, so nothing that
#   would have finished trips it. run_all.sh calls anything over 600s slow, and
#   that stays the line to watch — this is the harder stop behind it.
# Worst case falls from unbounded to ~30 minutes. Both are WALL clocks, so they
# hold against a DNS-layer stall, which no socket timeout does.
MARKET_BUDGET_S = float(os.environ.get("MARKET_BUDGET_S", "300"))
# Minimum spacing between consecutive scanner calls. See the loop below: this
# is enforced as a floor on the call-to-call interval, not added to it.
THROTTLE_GAP_S = float(os.environ.get("THROTTLE_GAP_S", "8"))
STAGE_BUDGET_S = float(os.environ.get("STAGE_BUDGET_S", "1800"))

# --- valuation model constants -------------------------------------------
# Every one of these is an ASSUMPTION and is surfaced in the tab's description.
ERP = 0.05                  # equity risk premium; the low end of the 5-6% band
RF_FALLBACK = 0.0471        # 10Y UST, used only if the live fetch fails
PROJ_YEARS = 7              # FLOOR for the explicit period; see FADE_PER_YEAR
# HOW LONG THE EXPLICIT FORECAST RUNS (2026-08-22). A fixed 7 years forced every
# company to reach steady state at the same moment, which means an arbitrary fade
# SPEED: a 5% grower crawled to 3% at 0.3pp a year while a 25% grower had to slam
# from 25% to 3% at 3.1pp a year. The second is the real problem — applying a
# perpetuity from year 8 to a business still compounding hard in year 7 is a
# discontinuity, and it is why so many rows fell under the confidence floor.
#
# The explicit period now runs until growth has decayed to the terminal bar at a
# constant ~1.25pp a year, floored at PROJ_YEARS and capped at MAX_PROJ_YEARS.
# ONE-SIDED ON PURPOSE: no company gets a SHORTER forecast than before, only the
# fast growers whose terminal was least defensible get a longer one.
#
# Measured on the live tape: median FDep 31.1% -> 36.3%, rows under the 30% floor
# 48.5% -> 41.0%. A blanket 10 years scored better (32.2%) and is deliberately NOT
# used — stretching a mature company's forecast to a decade does not make years
# 8-10 knowable, it relabels terminal assumption as explicit forecast. The
# remaining low-confidence share is largely irreducible, and saying so is worth
# more than a flattered number.
# THE ANSWER, AFTER MEASURING FOUR OPTIONS: the horizon stays FIXED at 7 years.
#   fixed 7y                     48.5% of rows under the confidence floor
#   adaptive, floored at 5y      62.0%  — WORSE; most names are low-growth and got
#                                        a shorter horizon, pushing value terminal-ward
#   blanket 10y                  32.2%  — best number, but stretching a mature
#                                        company's forecast to a decade does not make
#                                        years 8-10 knowable; it relabels terminal
#                                        assumption as explicit forecast
#   one-sided adaptive 7-15y     41.0%  — principled on paper, DISQUALIFIED in
#                                        testing: it gave META 15 years, which lifted
#                                        FDep to 0.70 but collapsed its required exit
#                                        multiple to 2.6x and turned implied growth
#                                        NEGATIVE. The stock flipped from "demanding"
#                                        to "priced low" purely because the model was
#                                        told to assume fifteen years of compounding
#                                        at 25%. That is not a better reading, it is a
#                                        more flattering assumption.
# A low FDep on an expensive, capex-heavy company is a FACT ABOUT THAT VALUATION,
# not a defect in the metric — the near-term cash flows really are small next to the
# price. The metric is a confidence filter, and filters are not supposed to be
# maximised. Correlation of FDep with EV/EBITDA is -0.33 on the live tape.
FADE_PER_YEAR = None        # (unused; kept so the reasoning above stays attached)
MAX_PROJ_YEARS = PROJ_YEARS
# THE TERMINAL CEILING — nominal, and that word does the work.
# This model runs in NOMINAL dollars, so the ceiling must be nominal GDP growth,
# not real. Live from TradingView economics on 2026-08-22: US real GDP +2.1% YoY,
# US inflation +3.4% YoY, so nominal GDP is compounding near 5.5%. A 3% NOMINAL
# terminal therefore assumes the company SHRINKS in real terms forever, which is a
# far harsher test than the economics require and marks names demanding when they
# are merely keeping pace with inflation.
# Env-gated rather than hardcoded so the bar can be moved and measured without the
# bar be moved and measured without a code edit. Default is 4.00% as of 2026-08-22.
TERMINAL_G_BAR = float(os.environ.get("TERMINAL_G_BAR", "0.04"))
FADE_FLOOR, FADE_CAP = -0.05, 0.25   # clamp the starting REVENUE growth into sanity
# THE TERMINAL MUST PAY FOR ITS OWN GROWTH (2026-08-23). Until today the terminal
# capitalised the final explicit flow as f*(1+g)/(WACC-g), i.e. the business grew
# 4% a year forever WITHOUT REINVESTING A CENT. That is only possible at infinite
# return on capital. Sustainable growth is an identity, not an opinion:
#
#     g  =  reinvestment rate  x  ROIC        ->    reinvestment = g / ROIC
#
# Measured on the live tape before the fix: at the median 12% ROIC the terminal
# cash flow was overstated 50%, at 8% ROIC 100%, at 5% ROIC 339%. The bias ran
# ONE WAY (everything read cheaper than it is) and scaled with 1/ROIC, so the
# names flattered most were the capital-hungry ones least able to convert growth
# into value — exactly backwards for a screen. SHIPPED EFFECT, measured against
# the 2026-08-22 file it replaced: median required growth 1.6% -> 16.4%, median
# hurdle -5.9pp -> +8.7pp, 281 of 918 negative hurdles flipped positive, and 642
# rows turned out to have NO perpetuity growth rate that justifies their price
# once the terminal pays for itself (see implied_perp_g).
#
# WHICH ROIC APPLIES IN PERPETUITY is its own assumption, so it is stated rather
# than buried. Competition erodes excess returns, and a terminal is by definition
# a steady state, so the terminal return fades from the company's current ROIC
# toward its own WACC. At the default 0.5 the fade is half-way: a 30% ROIC name
# discounting at 10% earns 20% in the terminal. Two properties earn this shape:
#   * At fade = 1.0 (terminal ROIC == WACC) the terminal collapses to NOPAT/WACC
#     and growth stops mattering, which is the textbook no-excess-returns result.
#   * Flooring terminal ROIC at WACC guarantees d(TV)/dg > 0, which is what makes
#     the implied-growth bisection below safe. Do not remove that floor.
TERMINAL_ROIC_FADE = float(os.environ.get("TERMINAL_ROIC_FADE", "0.5"))
ROIC_CAP = 0.60             # a 100%+ ROIC is a small-denominator artefact, not a moat
MAX_REINVEST = 0.95         # never let the terminal flow round to zero
FDEP_FLOOR = 0.30           # explicit PV below this share of EV = low confidence
MIN_DEBT_ASSETS = 0.01      # below this, cost-of-debt ratios are rounding noise
MIN_WACC_SPREAD = 0.01      # WACC must clear terminal g by this or TV explodes
# DENOMINATOR COLLAPSE. Any ratio X/Y explodes as Y approaches zero, and EBITDA and
# operating cash flow both routinely approach zero on the software cohort this
# dashboard follows. Measured on the live tape before the guard: 68 names printed
# EV/EBITDA above 100x, 17 above 500x (LASR 2,573x) and 5 NEGATIVE; SBC reached
# 3,708% of operating cash flow. None of those are valuations — they are division
# by almost nothing. A multiple is only meaningful when the denominator is a real
# share of the business, so both are floored against revenue.
MIN_EBITDA_MARGIN = 0.05    # EBITDA under 5% of revenue -> multiples are noise
MIN_OCF_MARGIN = 0.05       # (retired with sbc_ocf 2026-08-23; see derive)
# A margin floor alone was not enough. Cloudflare clears it (5.7% EBITDA margin on
# $2.5bn revenue) and still prints 726x, which is arithmetically true and carries no
# readable information — nobody can distinguish 200x from 700x, and leaving it in
# flattens the percentile scale for every other name in the sector. Above the cap the
# multiple is nulled and the right lens is EV/Sales on the ▦ Fundamentals face.
MAX_EBITDA_MULT = 100
# SBC as a share of revenue is meaningless for a company with almost no revenue —
# pre-revenue biotech printed 154,922% on $0.03m of sales. Real businesses only.
MIN_REV_FOR_SBC = 50e6
MIN_DEBT_GROWTH = 0.15      # marginal cost needs the book to have grown this much

# QUARTERLY COST OF DEBT (2026-08-22). The annual method matched a full year of
# interest against an average of two year-end balances, which understates every
# company that issued mid-year — worst exactly for the heavy new issuers a credit
# screen exists to find. META derived 2.5% against a known 5.75% coupon.
# The quarterly ladder shrinks the accrual window from 12 months to 3, and lets the
# marginal rate be measured as a clean before/after around the quarter the debt
# actually jumped. Q4 DURATIONS ARE DELIBERATELY ABSENT from the ladder: filers
# report a full year and let Q4 be derived, so CY2025Q4 returns 367 filers against
# 3,920 for CY2025Q1 — including it would look like a collapse in coverage.
Q_DUR = ["CY2025Q1", "CY2025Q2", "CY2025Q3", "CY2026Q1", "CY2026Q2"]
Q_INST = ["CY2024Q4I", "CY2025Q1I", "CY2025Q2I", "CY2025Q3I", "CY2025Q4I",
          "CY2026Q1I", "CY2026Q2I"]
# A raise needs one FULL quarter of interest behind it before its cost can be read.
# META's April-2026 issue is ~4 months old, so the first clean quarter (Jul-Sep) is
# not filed yet — that row is nulled and flagged rather than guessed at.
MIN_STABLE_DRIFT = 0.15     # |debt change| under this = a clean quarter to rate on
# ACCRUAL ONLY on the quarterly path. Interest EXPENSE accrues daily, so one
# quarter x 4 is a fair annualisation. Interest PAID is cash, and corporate bonds
# pay semi-annually — one quarter of cash x 4 is a coin flip on whether a coupon
# date fell inside it. META read 1.93% that way against a real book cost near 5%.
# Cash-paid names therefore fall back to the ANNUAL calculation, where a full year
# of payments washes the lumpiness out, and are labelled so in the Basis column.
Q_INT_TAGS = ["InterestExpense", "InterestExpenseDebt",
              "InterestExpenseNonoperating", "InterestAndDebtExpense"]

# Structurally invalid where borrowing IS the business model.
MASK_SECTORS = {"Financials", "Real Estate"}
# accruals and dso join the list for the same reason fundamentals.json masks
# fcf_conv: a bank's operating cash flow is dominated by loan origination and
# repayment, which have nothing to do with earnings quality, and its receivables
# are not trade receivables. Both would print a confident number meaning nothing.
MASKED = ["cod_eff", "cod_marg", "cod_spread", "debt_raised_pct", "implied_x",
          "implied_g", "g_unbounded", "fdep",
          # sbc_rev joins the list because the SEC `Revenues` concept is not
          # revenue for a bank or a REIT — it is gross interest and fee flow, so
          # the ratio was printing 4,736% on one financial and -100% on several
          # others. 441 rows were showing a number that meant nothing.
          "sbc_rev",
          "dcf_rev", "dcf_fcf", "dcf_ebit", "dcf_ebitda", "dcf_ev", "dcf_g0", "dcf_ok", "ocf_ebitda", "capex_int", "dio",
          "dso", "accruals", "ev_ebitda_now", "x_vs_now", "req_g0", "req_cagr",
          "hurdle", "hurdle_basis", "rev_cagr5", "rev_cagr3", "rev_vol",
          "roic", "roic_spread"]

# Extra scanner columns — none of these are pulled by fetch_us_fundamentals.
# All were re-probed against a healthy endpoint on 2026-08-22; the ones that
# came back null under every spelling (interest expense, DSO/DIO, SBC) are the
# reason the SEC half of this file exists.
COLS_BASE = [
    "name", "close", "market_cap_basic", "enterprise_value_current",
    # For fetch_fundamentals.fresh_cap(): the share count and the three closes
    # before `close`, which say which close TradingView struck the cap on.
    "total_shares_outstanding", "close[1]", "close[2]", "close[3]",
    "total_revenue_ttm", "ebitda_ttm", "ebit_ttm", "net_income_ttm",
    "return_on_assets", "asset_turnover_current", "beta_5_year", "beta_1_year",
    "total_revenue_yoy_growth_ttm",
    # Fiscal revenue HISTORY — an array of up to 20 years, newest first. It is
    # what the Hurdle base is built from; see _rev_history for the measurement
    # that chose a five-year window over one, three, seven and ten.
    "total_revenue_fy_h",
    # --- the fields that let this face leave the US -----------------------
    # All four were probed live on every market endpoint. The field CATALOGUE is
    # identical across markets (3,771 names, byte-identical US vs India); only
    # POPULATION differs, which is why the annual twins below are load-bearing.
    "effective_interest_rate_on_debt_fy",   # cost of debt, 93-98% every market
    "receivables_turnover_fy",              # -> DSO = 365 / turnover
    "invent_turnover_fy",                   # -> DIO = 365 / turnover
]

# (canonical, preferred TTM/FQ column, FY fallback). India files no quarterly
# balance sheet at all (SEBI does not require one) — its `_fq` columns run 7-12%
# populated against 99%+ annual, and free_cash_flow_ttm is 1.3% against 99.5%.
# Japan's cash flow is 27.6% TTM vs 100% FY, Hong Kong's 69% vs 99%.
FALLBACK = [
    ("fcf",    "free_cash_flow_ttm",              "free_cash_flow_fy"),
    ("ocf",    "cash_f_operating_activities_ttm", "cash_f_operating_activities_fy"),
    ("capex",  "capital_expenditures_ttm",        "capital_expenditures_fy"),
    ("assets", "total_assets",                    "total_assets_fy"),
    ("equity", "total_equity_fq",                 "total_equity_fy"),
    ("debt",   "total_debt",                      "total_debt_fy"),
    ("goodwill", "goodwill",                      "goodwill_fy"),
    ("fcf_g",  "free_cash_flow_yoy_growth_ttm",   "free_cash_flow_yoy_growth_fy"),
]
# The income-statement levels this face reads, with their FY twins: the same
# whole-statement switch the Fundamentals face uses (fetch_fundamentals.IS_FY).
VAL_IS = ("rev", "ni", "ebit", "ebitda")
COLS = list(dict.fromkeys(COLS_BASE + sorted({c for _, a, b in FALLBACK for c in (a, b)})
                          + income_statement_cols(VAL_IS)
                          + ["total_revenue_yoy_growth_fy"]))

# SEC concepts. (tag, unit, kind) — kind "d" = duration (flow), "i" = instant
# (balance). Fallbacks exist because filers tag the same economics differently:
# InterestExpense vs InterestExpenseDebt, Revenues vs the ASC-606 mouthful.
SEC_FLOW = {
    # Ordered by preference, NOT by coverage. InterestExpense is the accrual
    # figure that matches the income statement and is the right numerator;
    # InterestPaidNet is cash interest from the cash-flow supplemental note and
    # covers 4,098 filers against InterestExpense's 1,071, so it rescues most of
    # the tape at the cost of mixing bases. Which basis each row used is
    # recorded in `cod_basis` rather than blended silently.
    "interest":  ["InterestExpense", "InterestExpenseDebt",
                  "InterestExpenseNonoperating", "InterestAndDebtExpense",
                  "InterestPaidNet"],
    "ocf":       ["NetCashProvidedByUsedInOperatingActivities",
                  "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "sbc":       ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "revenue":   ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"],
    "cogs":      ["CostOfGoodsAndServicesSold", "CostOfRevenue"],
    "proceeds":  ["ProceedsFromIssuanceOfLongTermDebt",
                  "ProceedsFromIssuanceOfSeniorLongTermDebt"],
}
SEC_INST = {
    "ar":        ["AccountsReceivableNetCurrent"],
    "inv":       ["InventoryNet"],
    "debt":      ["LongTermDebt", "LongTermDebtNoncurrent",
                  "LongTermDebtAndCapitalLeaseObligations",
                  "DebtLongtermAndShorttermCombinedAmount"],
}

PCT_FIELDS = {                      # metric -> higher_is_better
    "accruals": False, "asset_turn": True, "goodwill_pct": False,
    "capex_int": False, "ocf_ebitda": True,
    "dso": False, "dio": False,
    # cod_marg / cod_spread no longer get a percentile: they ride as a badge on the
    # CoD cell rather than owning columns, so a within-sector rank of 80 rows had
    # nothing to shade.
    "cod_eff": False,
    "sbc_rev": False, "fcf_sbc_yield": True, "equity_assets": True,
    # ONE PERCENTILE FOR THE IMPLIED BAND (2026-08-23). implied_g, req_g0 and
    # hurdle rank-correlate +0.93 to +0.96 with each other and +0.85 to +0.90 with
    # implied_x — PCA on the band's ranks puts 76.9% on PC1 and 91.5% on PC1+PC2.
    # Shading four columns by their own within-sector percentile paints ONE factor
    # four times, so an expensive name reads as four independent warnings and the
    # quality/credit half of the row is visually drowned. implied_x carries the
    # rank (it is also the most robust: rank correlation 0.998 under a realistic
    # beta error, against 0.979-0.985 for the others); the rest render against
    # ABSOLUTE thresholds that mean something — zero for hurdle, the 4% bar for
    # implied g — which is also how the deleted g_gap column's information is kept.
    "implied_x": False, "roic_spread": True,
}


# ---------------------------------------------------------------- transport
def _get(url, host, tries=3):
    req = urllib.request.Request(url, headers={
        "User-Agent": SEC_UA, "Accept-Encoding": "gzip", "Host": host})
    def _one():
        with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw)
    for a in range(tries):
        try:
            # See scan() above: the socket timeout does not bound DNS.
            return common.with_deadline(_one, 90, label="sec")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None                      # concept simply not filed
            if a == tries - 1:
                raise
            time.sleep(2 * (a + 1))
        except Exception:                        # noqa: BLE001
            if a == tries - 1:
                raise
            time.sleep(2 * (a + 1))
    return None


def scan(mkey="US"):
    """The TradingView half, for one market. Mirrors fetch_fundamentals.scan(),
    including its throttle guard — a throttled reply is HTTP 200 with an empty
    data array, so it has to be raised into the retry path explicitly or it
    sails through.

    The cap floor is converted to the LISTING currency: a shared $300M literal
    would mean $2M in Tokyo and $210k in Seoul."""
    m = markets.MARKETS[mkey]
    filt = [
        {"left": "market_cap_basic", "operation": "egreater",
         # per-market floor, not the shared one — see
         # fetch_fundamentals.market_floor_usd for why the two layers
         # must agree with the UNIVERSE floor, not with each other
         "right": market_floor_usd(mkey) * _local_per_usd(mkey)},
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
    ]
    if m["exchanges"]:
        filt.append({"left": "exchange", "operation": "in_range",
                     "right": m["exchanges"]})
    body = json.dumps({
        "columns": COLS, "filter": filt,
        "range": [0, 9000],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "markets": [m["scan"]],
    }).encode()
    url = f"https://scanner.tradingview.com/{m['scan']}/scan"
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    need = MIN_SCAN_ROWS.get(mkey, 100)
    data = []
    def _one():
        with urllib.request.urlopen(req, timeout=90, context=CTX) as r:
            return json.load(r).get("data", [])
    for attempt in range(4):
        try:
            # WALL-CLOCK BOUND, not just a socket timeout. urlopen's timeout does
            # not cover name resolution, so a DNS-layer stall walks straight past
            # it — that is how one nightly spent 21,789s here on 2026-09-04 while
            # every neighbouring run did the same work in 250s. 120s is generous
            # against the 90s socket timeout and still bounds the damage.
            data = common.with_deadline(_one, 120, label=f"scan {mkey}")
            if len(data) < need:
                raise RuntimeError(f"only {len(data)} rows — TradingView is throttling")
            break
        except Exception as e:                   # noqa: BLE001
            if attempt == 3:
                raise
            wait = 15 * (attempt + 1)
            print(f"  scanner {type(e).__name__} ({e}) — retry {attempt + 2}/4 in {wait}s")
            time.sleep(wait)
    df = pd.DataFrame([d["d"] for d in data], columns=COLS)
    df["tv"] = [d["s"] for d in data]
    return df


def risk_free(detail=False):
    """{market: 10Y sovereign yield}, one scanner call for all eight.

    WAS ^TNX for everything. Discounting an INR cash flow at the US Treasury
    yield is wrong by ~2pp before a single company-specific input is read, and a
    WACC standing on the wrong risk-free rate is wrong in a way nobody notices.
    markets.risk_free() pulls TVC:{US,IN,JP,KR,HK,TW,CA,SG}10Y together and
    prints which tier each market landed on (live / cache / captured fallback /
    guarded — a vendor bad print yield_guard replaced with its last clean close).
    """
    return markets.risk_free(detail=detail)


# --------------------------------------------------------------------- SEC
# SEC's company_tickers.json holds ONE RECORD PER TICKER, NOT one per company.
# A CIK with several listed lines — dual-class common (GOOG/GOOGL, BRK-A/BRK-B),
# every preferred series (JPM-PC…JPM-PM), even the ETNs a bank issues off its own
# CIK (VYLD, AMJB) — appears once for each. Measured 2026-09-04: 10,412 records
# over 8,005 CIKs, 1,452 of them (18%) carrying more than one ticker, up to 32 on
# a single CIK.
_SEC_TICKERS = None                 # memo: one HTTP call serves both views below


def _sec_tickers():
    """[(cik, ticker)] for EVERY line SEC lists, normalised to universe form.

    SEC tickers are US-only by definition, which is exactly norm_us's domain
    (it rewrites TradingView's BRK.B to the universe's BRK-B; SEC already
    writes the dash, so the call is a no-op there and a guard everywhere else).
    norm_us, NOT norm_sym: the helper was renamed in the multi-market refactor
    and this one call site was missed, which raised NameError on every run and
    took the WHOLE SEC path down with it — silently, because main() catches the
    failure and falls back to TradingView's effective rate. Fixed 2026-09-04.
    """
    global _SEC_TICKERS
    if _SEC_TICKERS is None:
        m = _get("https://www.sec.gov/files/company_tickers.json", "www.sec.gov")
        rows = [(int(v["cik_str"]), norm_us(v["ticker"]))
                for v in (m or {}).values() if v.get("ticker")]
        # RAISE, don't memoise an empty list. _get returns None on a 404, and an
        # empty map would send the US half back to the TradingView fallback with
        # no message at all — the exact silent-blackout failure this file has
        # already been bitten by twice. main() catches this and says so.
        if not rows:
            raise RuntimeError("SEC company_tickers.json came back empty")
        _SEC_TICKERS = rows
    return _SEC_TICKERS


def cik_by_ticker():
    """TICKER -> CIK, keeping every line SEC lists. THE DIRECTION derive() NEEDS.

    derive() joins the dashboard's own symbol to an XBRL frame keyed on CIK, so
    the map it wants is ticker -> CIK — and THAT direction is lossless: a ticker
    belongs to exactly one filer (measured 2026-09-04: 0 collisions across all
    10,412 records after norm_us). The CIK direction is not, which is how this
    file lost 2,407 of them: cik_map() built a CIK-keyed dict and derive()
    inverted it, so for every multi-ticker CIK only the LAST record in file
    order survived — CIK 19617 resolved to JPM-PM rather than JPM, Alphabet's to
    GOOGN, Berkshire's to BRK-A. Those companies then read as if they had no
    filings at all: no SBC, no SEC cost of debt, no debt delta, silently.
    Building the ticker map directly instead of inverting a lossy one took US
    rows with a resolvable CIK from 2,965/3,647 (81.3%) to 3,598 (98.7%), and it
    is the only form that can serve BOTH lines of a dual-class pair — 16 CIKs
    have two or more of their tickers in this dashboard's universe (GOOG+GOOGL,
    FOXA+FOX, NWSA+NWS, BF-A+BF-B, LBTYA/B/K…), and a CIK-keyed map can by
    construction only ever feed one of them.
    """
    return {t: c for c, t in _sec_tickers()}


# Suffix classes that are NOT the common line. Deliberately conservative: -A/-B/
# -C/-K are share classes of common (BRK-B, BF-A, CIG-C, PBR-A) and must survive.
# The NASDAQ fifth-letter convention is NOT applied — it would demote GOOGL, a
# Class A common, as a preferred.
_NON_COMMON = re.compile(r"-(P[A-Z]*|W[A-Z]*|R[A-Z]*|U)$")


def cik_map(prefer=None):
    """CIK -> ONE ticker: the common-stock line where SEC lists several.

    The lossy direction, kept because a CIK-indexed frame still has to be
    LABELLED with something a human recognises (study_fcf_persistence.py). Use
    cik_by_ticker() for joins; this is for display.

    `prefer` is the reference ticker set to cross-check against — default, the
    dashboard's own universe. That is the signal to trust: no field in SEC's
    record marks common vs preferred, and every cheap heuristic gets some real
    case wrong (shortest picks GOOG over GOOGL; "no suffix" picks the ETN VYLD
    over JPM). Which line the dashboard actually carries settles 615 of the 631
    multi-ticker CIKs it covers outright. The rest fall back to: not a
    preferred/warrant/right/unit suffix, then shortest, then alphabetical — a
    tie-break, not a classifier, and it only ever moves a label on a company
    this dashboard does not carry.
    """
    if prefer is None:
        try:
            prefer = set(joins()[0].values())
        except Exception:                        # noqa: BLE001
            prefer = set()                       # heuristic-only, still better
    by_cik = {}
    for cik, t in _sec_tickers():
        by_cik.setdefault(cik, []).append(t)
    rank = lambda t: (0 if t in prefer else 1,   # noqa: E731
                      1 if _NON_COMMON.search(t) else 0, len(t), t)
    return {cik: min(ts, key=rank) for cik, ts in by_cik.items()}


def frame(tag, unit, period):
    """One concept, one period, EVERY filer — the call shape that makes this
    affordable. Returns {cik: value}."""
    d = _get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/{unit}/{period}.json",
             "data.sec.gov")
    if not d or "data" not in d:
        return {}
    return {int(r["cik"]): r["val"] for r in d["data"] if r.get("val") is not None}


def sec_block(periods, use_cache=True):
    """Pull every concept for every period, coalescing tag fallbacks.

    Cached to disk because these are ANNUAL figures — re-pulling them on a
    nightly run would be ~15 wasted calls against a filing that changes four
    times a year. Cache is keyed by the period set, so changing the periods
    invalidates it automatically.
    """
    key = "|".join(f"{k}={v}" for k, v in sorted(periods.items()))
    if use_cache and CACHE.exists():
        try:
            c = json.loads(CACHE.read_text())
            if c.get("key") == key:
                print(f"  SEC: cache hit ({c['n_calls']} calls saved)")
                return {k: {int(ck): cv for ck, cv in v.items()}
                        for k, v in c["data"].items()}
        except Exception:                        # noqa: BLE001
            pass

    out, calls = {}, 0
    for slot, tags in SEC_FLOW.items():
        for label, per in periods.items():
            if not label.startswith("d_"):
                continue
            acc = {}
            for tag in tags:                     # first tag wins per filer
                got = frame(tag, "USD", per)
                calls += 1
                for cik, v in got.items():
                    acc.setdefault(cik, v)
                if slot == "interest":
                    # Interest is ALSO kept per tag. The marginal-cost figure is
                    # a difference between two years, so the two must come from
                    # the SAME concept — pairing accrued InterestExpense in one
                    # year against cash InterestPaidNet in the other produces a
                    # difference that is a change of basis, not a change of rate.
                    out[f"itag_{tag}_{label[2:]}"] = dict(got)
                time.sleep(0.12)                 # SEC fair-access: <10 req/s
            out[f"{slot}_{label[2:]}"] = acc
    for slot, tags in SEC_INST.items():
        for label, per in periods.items():
            if not label.startswith("i_"):
                continue
            acc = {}
            for tag in tags:
                got = frame(tag, "USD", per)
                calls += 1
                for cik, v in got.items():
                    acc.setdefault(cik, v)
                time.sleep(0.12)
            out[f"{slot}_{label[2:]}"] = acc
    # --- quarterly ladder for cost of debt ------------------------------
    for per in Q_DUR:
        acc = {}
        for tag in Q_INT_TAGS:                      # accrual only — see Q_INT_TAGS
            got = frame(tag, "USD", per)
            calls += 1
            for cik, v in got.items():
                acc.setdefault(cik, (v, tag))       # carry the tag for basis pairing
            time.sleep(0.12)
        out[f"qint_{per}"] = {k: list(v) for k, v in acc.items()}
    for per in Q_INST:
        acc = {}
        for tag in SEC_INST["debt"]:
            got = frame(tag, "USD", per)
            calls += 1
            for cik, v in got.items():
                acc.setdefault(cik, v)
            time.sleep(0.12)
        out[f"qdebt_{per}"] = acc

    print(f"  SEC: {calls} calls, "
          f"{max((len(v) for v in out.values()), default=0)} filers at best coverage")
    CACHE.write_text(json.dumps({"key": key, "n_calls": calls, "data": out}))
    return out


# ----------------------------------------------------------------- derive
def terminal_g(wacc, bar=None):
    """The perpetuity growth rate, floored off WACC so the terminal is bounded.

    `bar` is now PER MARKET (markets.terminal_bar) rather than a single 4%. A
    perpetual nominal growth rate is a statement about an ECONOMY, and Japan's
    is not America's: the bar runs 4.04% in the US, 6.15% in India, 2.18% in
    Japan and 1.20% in Taiwan. Defaults to the US constant so every existing
    caller keeps its behaviour.
    """
    if bar is None:
        b = pd.Series(TERMINAL_G_BAR, index=wacc.index)
    elif isinstance(bar, pd.Series):
        b = bar.reindex(wacc.index)          # per-row, after markets are concatenated
    else:
        b = pd.Series(float(bar), index=wacc.index)
    return b.where(wacc - b > MIN_WACC_SPREAD, wacc - MIN_WACC_SPREAD)


def terminal_roic(roic, wacc):
    """The return on capital the business earns FOREVER, not the one it earns now.

    Fades the current return half-way to the cost of capital (see
    TERMINAL_ROIC_FADE) and FLOORS IT AT WACC. The floor is not cosmetic: it is
    what guarantees terminal value is monotone increasing in g, which is what
    makes the bisection in `implied_perp_g` safe. Proof, for the record —

        d/dg ln TV  =  1/(1+g)  -  1/(R-g)  +  1/(w-g)

    and R >= w makes the last two terms sum to >= 0, so the derivative is
    strictly positive for g > -1. Drop the floor and the solve can find two
    roots.

    A missing ROIC falls back to WACC, i.e. full competitive equilibrium. That
    is the standard mature-company assumption and the conservative one, so a
    company with no readable balance sheet is never flattered by the gap.
    """
    r = wacc + TERMINAL_ROIC_FADE * (roic.clip(upper=ROIC_CAP) - wacc)
    return r.where(r.notna(), wacc).clip(lower=wacc)


def terminal_value(f, g, wacc, roic_t):
    """Capitalise the final explicit flow NET OF THE REINVESTMENT growth requires.

    The one line that was missing: `1 - g/ROIC`. Growing at g costs g/ROIC of
    every dollar of profit, forever, and the old form handed that cash to the
    owner as well as spending it. Reinvestment is floored at zero rather than
    allowed to go negative — a shrinking business really does release working
    capital, but crediting a terminal with liquidation proceeds is a stretch the
    rest of this file would not make.
    """
    rr = (g / roic_t).clip(lower=0, upper=MAX_REINVEST)
    return f * (1 + g) * (1 - rr) / (wacc - g)


def implied_perp_g(tv_req, f, wacc, roic_t, lo=-0.50, iters=48):
    """Invert `terminal_value` for g — the perpetuity growth a terminal demands.

    Was a closed form while the terminal ignored reinvestment; the `1 - g/ROIC`
    term makes it a quadratic, and rather than hand-derive a root and pick the
    economically meaningful branch this bisects the SAME function the forward
    run capitalises with. Monotone by the argument in `terminal_roic`, so 48
    iterations resolve it exactly.
    """
    lo0 = pd.Series(float(lo), index=f.index)
    hi0 = pd.Series(wacc - 0.005, index=f.index).astype(float)   # clear of the pole
    lo, hi = lo0.copy(), hi0.copy()
    for _ in range(iters):
        mid = (lo + hi) / 2
        under = terminal_value(f, mid, wacc, roic_t) < tv_req
        lo = lo.where(~under, mid)
        hi = hi.where(under, mid)
    g = (lo + hi) / 2
    # A row that finished on a bound ran out of room rather than solving, and the
    # two bounds mean opposite things.
    #
    # THE TOP BOUND IS THE INTERESTING ONE, and it is new. Once the terminal has to
    # fund its own growth there is a CEILING on what a business can be worth: with
    # terminal ROIC at the cost of capital, terminal value simplifies to NOPAT/WACC
    # no matter what g is, because growth at your cost of capital creates nothing.
    # A price above that ceiling cannot be justified by ANY growth rate — it can
    # only be justified by the company earning above its cost of capital forever.
    # That is the most demanding reading this file can produce, so it is returned as
    # a FLAG rather than dropped: nulling it silently turned the strongest signal on
    # the face into a blank cell on 542 rows.
    #
    # The bottom bound just means the price sits below even a shrinking-forever
    # terminal, which is a statement about a one-off in trailing cash flow. Nulled.
    unbounded = g > hi0 - 1e-4
    return g.where(~unbounded & (g > lo0 + 1e-4)), unbounded


def _fade_path(d, g0, wacc, gt, yrs):
    """The explicit forecast path — SHARED BY BOTH DIRECTIONS OF THE MODEL.

    Factored out of reverse_dcf on 2026-08-23 rather than copied. A reverse
    solve is only meaningful if it inverts the EXACT forward run; two hand-kept
    copies of a fade schedule drift on the first edit and then the "expectation
    gap" is measuring the difference between two models rather than between the
    price and a view. One function, called twice.

    Returns (pv, f_final, fade): the discounted explicit period, the last
    explicit free cash flow, and the cumulative growth multiplier that terminal
    EBITDA has to travel as well.
    """
    rev0, fcf = d["revenue"], d["fcf"]
    m0 = fcf / rev0.where(rev0 > 0)                       # today's FCF margin
    # Per-market statutory rate, carried on the frame as a column so this
    # function stays signature-compatible after the markets are concatenated.
    nopat = d["ebit"] * (1 - d["tax"])
    mT = nopat / rev0.where(rev0 > 0)                     # margin once capex ~ D&A
    # Guard the target: a loss-making or absurd NOPAT margin would fade the forecast
    # somewhere meaningless, so those rows keep a flat margin (mT = m0).
    mT = mT.where((nopat > 0) & mT.between(-0.5, 0.6), m0)

    pv = pd.Series(0.0, index=d.index)
    fade = pd.Series(1.0, index=d.index)         # cumulative growth over the path
    rev_t, f = rev0.copy(), fcf.copy()
    for yr in range(1, MAX_PROJ_YEARS + 1):
        live = yrs >= yr                         # rows whose horizon still runs
        g = g0 + (gt - g0) * (yr / yrs)          # linear fade, per-row length
        rev_t = rev_t.where(~live, rev_t * (1 + g))
        fade = fade.where(~live, fade * (1 + g))
        m = m0 + (mT - m0) * (yr / yrs)          # margin fades alongside growth
        f = f.where(~live, rev_t * m)
        pv = pv.where(~live, pv + f / (1 + wacc) ** (yr - 0.5))
    return pv, f, fade


def forward_ev(d, g0, wacc, gt, yrs, roic_t):
    """FORWARD DCF — the enterprise value a growth assumption implies.

    The direction the desk calls "our expectations". Not shipped as a column
    and never will be: run across 3,500 names it ranks the assumption
    generator, not the companies. It exists here because the reverse solve
    below needs something to invert, and because a per-name panel needs it.
    """
    pv, f, _ = _fade_path(d, g0, wacc, gt, yrs)
    return pv + terminal_value(f, gt, wacc, roic_t) / (1 + wacc) ** (yrs - 0.5)


def implied_g0(d, wacc, gt, yrs, roic_t, lo=-0.50, hi=1.50, iters=48):
    """REVERSE DCF ON THE EXPLICIT PATH — the growth today's price demands.

    THE SECOND INVERSION, added 2026-08-23. reverse_dcf below holds the growth
    path at the company's own revenue growth and solves for the TERMINAL value.
    This one does the opposite: it fixes the terminal at the 4% nominal-GDP bar
    and solves for the STARTING growth rate that makes the model return today's
    enterprise value. Same equation, different unknown.

    Why both are worth having: the terminal solve answers "what does the price
    need someone to pay for this later", which is the honest question for a
    mature business. This one answers "how fast does the price need this to
    grow", which is the question you can check against the company's own record
    and against management's guidance — and it is the number an analyst actually
    argues about. Neither is more correct; they load the same uncertainty onto
    different assumptions.

    NOTE ON UNITS, because it is easy to get wrong: the engine grows REVENUE at
    g and fades the free-cash-flow margin toward NOPAT margin separately, so the
    solved rate is a required REVENUE growth rate, directly comparable to the
    company's TTM revenue growth. It is not an FCF growth rate.

    Bisection, not a closed form: the margin fade makes enterprise value a
    piecewise-polynomial function of g0 with no clean inverse. Monotone
    increasing in g0 (more growth is always worth more at a fixed discount
    rate), so bisection is safe and 48 iterations resolve to ~4e-15.
    """
    lo = pd.Series(float(lo), index=d.index)
    hi = pd.Series(float(hi), index=d.index)
    for _ in range(iters):
        mid = (lo + hi) / 2
        cheap = forward_ev(d, mid, wacc, gt, yrs, roic_t) < d["ev"]
        lo = lo.where(~cheap, mid)               # model still under the price
        hi = hi.where(cheap, mid)
    return (lo + hi) / 2


PEER_BETA_MIN = 8           # sector peers needed before their median beta is used


def wacc_beta(d, tax):
    """(beta, source) per row for the cost of equity: the 5-year beta; else the
    1-year; else a PEER beta. Clipped to 0.3-3.0 like the 5-year always was.

    WHY (2026-10-30, owner: "Yes, add fallback"). WACC was beta5-only, so 176
    rows carried no WACC, ROIC-WACC or hurdle: 142 listed one to five years
    (TradingView serves their 1-year beta, ignored here until now) and 34 with
    no beta at all -- Jio Platforms (listed 2026-10-28, ~$137bn) among them.
    THE PEER BETA is the textbook bottom-up beta: each priced peer's 5-year beta
    is unlevered at its own debt/equity, beta_u = beta / (1 + (1 - tax) D/E);
    the median of the row's sector peers in this market (PEER_BETA_MIN or more,
    else the whole market) is relevered at the row's own D/E. `_peer` is the
    universe's GICS-11 sector, set by _market_frame before derive()."""
    b5, b1 = d["beta5"], d["beta1"]
    de = (d["debt"].clip(lower=0) / d["mcap"]).where(d["mcap"] > 0)
    lev = 1 + (1 - tax) * de
    bu = (b5.clip(0.3, 3.0) / lev).where(b5.notna() & lev.notna())
    grp = d["_peer"] if "_peer" in d.columns else pd.Series(None, index=d.index)
    cnt = bu.groupby(grp).transform("count")
    med = bu.groupby(grp).transform("median").where(cnt >= PEER_BETA_MIN)
    peer = (med.fillna(bu.median()) * lev.fillna(1.0)).clip(0.3, 3.0)
    beta = b5.where(b5.notna(), b1).clip(0.3, 3.0)
    src = pd.Series(np.where(b5.notna(), "5y", np.where(b1.notna(), "1y", "peer")),
                    index=d.index)
    beta = beta.where(beta.notna(), peer)
    src = src.where(beta.notna())
    return beta, src


def reverse_dcf(d, rf, mkey="US"):
    """What growth does today's price already require?

    Mechanically identical to Section 8 of the META reference model: hold price
    fixed, subtract the PV of an explicit FCF path, and see what terminal value
    the residual demands — expressed BOTH as an exit multiple and as a
    perpetuity growth rate.

    THE EXPLICIT PATH IS AN ASSUMPTION and is stated as one: current free cash
    flow grown at the company's own TTM revenue growth, faded linearly to the
    terminal bar over seven years. It is a convention, not a forecast. Two
    consequences are handled rather than hidden:
      * `fdep` reports how much of enterprise value the explicit period actually
        carries. Where that is small the whole exercise is a statement about the
        terminal assumption and the row is flagged.
      * The exit multiple is the PRIMARY output and implied g the secondary,
        because g sits inside a (WACC - g) denominator that explodes as g
        approaches WACC. Measured on the META model across a 4pp WACC band, the
        multiple moved 13% while implied g moved 40%.
    """
    ev, fcf, ebitda = d["ev"], d["fcf"], d["ebitda"]
    # THREE INPUTS ARE NOW PER MARKET, and each was a US constant standing in for
    # a local one:
    #   erp  — Damodaran convention, mature-market 5.00% plus the sovereign
    #          rating's default spread. 5.00% US/Canada .. 7.20% India (Baa3).
    #   tax  — the STATUTORY marginal rate. It sits in the after-tax cost of debt
    #          here and in NOPAT inside roic_net. At a flat 21% Japan's 30.6%
    #          burden is understated and Hong Kong's 16.5% overstated.
    #   bar  — the terminal growth ceiling, from the local sovereign 10Y.
    erp, tax = markets.erp(mkey), markets.tax(mkey)
    beta, beta_src = wacc_beta(d, tax)      # 5-year, else 1-year, else peer
    # Cost of equity via CAPM; cost of debt from the SEC block (US) or
    # TradingView's effective rate (elsewhere) where present, else the risk-free
    # rate plus a flat spread so a missing filing does not silently produce an
    # all-equity WACC on a levered company.
    coe = rf + beta * erp
    cod = d["cod_eff"].where(d["cod_eff"].between(0.01, 0.25), rf + 0.02)
    dv = d["debt"].clip(lower=0)
    wv = d["mcap"] + dv
    wacc = (coe * d["mcap"] / wv + cod * (1 - tax) * dv / wv).clip(0.05, 0.20)
    # THE SAME WACC ON A 1-YEAR BETA — not used to value anything, only to say how
    # much of the discount rate is an artefact of the estimation window.
    #
    # 5-year stays the driver and that is not a close call. Measured on the live
    # tape: the two betas correlate just +0.33, they disagree by more than 0.5 for
    # 45% of names, and the 1-year figure goes NEGATIVE for defensive names — KO
    # -0.04, AT&T -0.45 — which breaks CAPM outright (AT&T's cost of equity would
    # price below the risk-free rate). The clip below only rescues those rows by
    # overriding the input, and an input that needs rescuing for a fifth of the
    # tape is not an input. The 5-year window also has five times the observations.
    #
    # But the DISAGREEMENT is real information: it says this row's discount rate is
    # unstable. IBM is the case that prompted this — beta 0.69 vs 1.47, WACC 7.6%
    # vs 10.6%, and its required growth swings from -4.5% to +17.9%, flipping the
    # verdict from "priced low" to "terminal bet" on the estimation window alone.
    # Across the tape 8% of verdicts move. So the alternative is surfaced next to
    # the number rather than replacing it.
    coe1 = rf + d["beta1"].clip(0.3, 3.0) * erp
    wacc_alt = (coe1 * d["mcap"] / wv + cod * (1 - tax) * dv / wv).clip(0.05, 0.20)

    g0 = d["rev_g"].div(100).clip(FADE_FLOOR, FADE_CAP).fillna(0.05)
    # Terminal g must clear WACC by a margin or the perpetuity is unbounded.
    gt = terminal_g(wacc, markets.terminal_bar(rf))

    # Horizon is uniform (see the block on PROJ_YEARS for the four options measured
    # and why a variable one was rejected). Kept as a per-row Series rather than a
    # scalar so the machinery is already in place if a defensible variable horizon
    # is ever found.
    yrs = pd.Series(float(PROJ_YEARS), index=d.index)
    # CAPEX NORMALISATION (2026-08-22). Growing today's free cash flow at the revenue
    # rate silently assumes capex intensity stays at today's level FOREVER. For a
    # company in a build-out that is not a forecast, it is a freeze-frame: Meta is
    # spending 39% of revenue on capex, of which ~$67bn a year is GROWTH capex, not
    # maintenance. Held flat, its free cash flow can never recover, so the explicit
    # period stays tiny and the terminal has to carry everything.
    #
    # The fix is not to add growth capex back — that would hand the model its growth
    # for free, since the capex is what buys the growth. Instead the free-cash-flow
    # MARGIN is faded, in step with the growth fade, toward the margin the business
    # would run at maturity: once growth is at the terminal bar, capex only has to
    # cover depreciation, so free cash flow converges on NOPAT.
    #
    # SYMMETRIC, and that matters — it is not a thumb on the scale. Companies
    # under-investing today (free cash flow margin ABOVE their NOPAT margin, e.g.
    # Coca-Cola) fade DOWN and get slightly more demanding, not less.
    # Measured: median FDep 27.3% -> 28.1% tape-wide (most names have no distortion
    # at all, median maintenance/actual FCF ratio is 1.00x), but Meta 25% -> 35%,
    # Alphabet 10% -> 18%, Microsoft 14% -> 21%, Coca-Cola 24% -> 22%.
    # TERMINAL RETURN ON CAPITAL — see the TERMINAL_ROIC_FADE block. ROIC comes
    # from derive() on invested capital NET OF CASH: a company sitting on $80bn of
    # treasuries has not invested it in the business, and counting it as capital
    # employed halves the measured return (NVDA reads 62% on gross capital against
    # 100% net, and the vendor's own figure is 106%).
    roic_t = terminal_roic(d["roic"], wacc)
    pv, f, fade = _fade_path(d, g0, wacc, gt, yrs)
    # Terminal discounted at the SAME period as the final explicit flow (yrs - 0.5),
    # which is what the mid-year convention implies and what the reference META model
    # does. Using the full year instead moved that model's required exit multiple
    # from 9.55x to 10.06x — a 5% error against the benchmark this is validated on.
    disc_n = 1 / (1 + wacc) ** (yrs - 0.5)

    tv_req = (ev - pv) / disc_n                  # undiscounted terminal the price needs
    # EBITDA MUST travel the same fading path as free cash flow. Growing it at a
    # constant g0 while FCF fades overstated terminal EBITDA by 82% at a 20% starter
    # and understated the implied exit multiple — the primary column — by ~45%.
    ebitda_n = ebitda * fade
    # HALF A YEAR (2026-08-23). `tv_req` is the PERPETUITY-FORMULA terminal, which
    # under the mid-year convention equals the year-7 enterprise value divided by
    # (1+WACC)^0.5. That half-year is exactly why the discounting above carries an
    # exponent of (yrs - 0.5), and it is correct there. But a column that claims
    # "someone must buy this business in seven years at this multiple", and is read
    # straight against today's SPOT EV/EBITDA, needs the year-7 enterprise value —
    # not a quantity dated six months earlier. Measured: the multiple ran 4.2% light
    # at the median, and since the gap is sqrt(1+WACC) it ran 3.0% light on low-beta
    # names against 6.3% on high-beta ones, so it was not a constant a reader could
    # carry in their head — it tilted the cross-section toward risky names looking
    # cheap. 60 of 1,083 negative Re-rate rows flip positive once corrected.
    # ONLY the multiple is adjusted. implied_g inverts tv_req in the same units the
    # discounting uses, so it must keep the unadjusted figure.
    implied_x = tv_req * (1 + wacc) ** 0.5 / ebitda_n.where(ebitda_n > 0)
    implied_g, g_unbounded = implied_perp_g(tv_req, f, wacc, roic_t)

    out = pd.DataFrame(index=d.index)
    out["wacc"] = wacc
    out["coe"] = coe
    out["wacc_alt"] = wacc_alt.where(d["beta1"].notna())
    # which beta priced the cost of equity, shipped only where it is NOT the
    # 5-year (the writer drops nulls, so the 15k usual rows carry nothing)
    _alt = beta_src.notna() & (beta_src != "5y")
    out["beta_src"] = beta_src.where(_alt)
    out["beta_used"] = beta.where(_alt)
    # beta5 / beta1 are NOT re-emitted here — derive() already carries both, and
    # concatenating a second copy made d["beta5"] a DataFrame and had pandas warn
    # "columns are not unique, some columns will be omitted" on every run.
    # FLAGGED ON THE WACC GAP, NOT THE BETA GAP. Testing the betas directly (the
    # 0.5 rule the momentum face uses) produced false positives on exactly the rows
    # where it does not matter: AT&T's betas differ by 0.66 but both clip to the 0.3
    # floor and it is 48% debt-funded, so its WACC is 5.8% either way. What the
    # reader needs to know is whether the DISCOUNT RATE is unstable, so that is what
    # is measured. THRESHOLD SET BY THE DISTRIBUTION, not by taste: the median gap
    # is already 1.2pp, so marking anything above half a point lit 74% of rows and a
    # mark on three rows in four is wallpaper. 2.5pp sits just above the 75th
    # percentile and flags 24% — rare enough to notice, common enough to matter, and
    # it still catches every case that moves a verdict (IBM +3.0, META +3.9).
    out["beta_dis"] = ((wacc_alt - wacc).abs() > 0.025).where(
        d["beta1"].notna() & d["beta5"].notna())
    out["yrs"] = yrs
    # NOT re-emitted as `roic` — derive() already holds it, as the FRACTION this
    # model runs on, and concatenating a second column of the same name would make
    # d["roic"] a DataFrame. It is converted to display units once, after the concat.
    out["roic_t"] = 100 * roic_t
    # THE VALUE-CREATION TEST, added 2026-08-23 — the question nothing else on this
    # face asks. ROIC is what a dollar of capital EARNS; WACC is what it COSTS.
    # Below zero, every dollar the company reinvests makes the owner poorer and
    # growth is bad news, which is the one thing an expectations screen cannot see
    # by looking at expectations. Largely orthogonal to the implied band (Spearman
    # -0.155 against implied_x, -0.469 against hurdle): everything else here is a
    # variation on "how expensive is this", and this is "is it worth owning at any
    # price". Measured on the live tape, 53% of covered US names earn less than
    # their cost of capital, and 26% of the rows the OLD verdict logic chipped
    # `priced_low` sat in that group — a quarter of the cheap ideas were cheap for
    # a reason and the tab had no column that could say so.
    out["roic_spread"] = 100 * d["roic"] - 100 * wacc
    # --- inputs the per-name Expectations panel re-runs the model on -----------
    # The panel is a FORWARD DCF driven by a slider, and it has to invert exactly
    # the same engine this file just ran or the break-even it marks would not be
    # the Req g in the row above it. Rather than ship a second implementation's
    # worth of derived numbers, ship the five raw inputs and let the panel rebuild
    # _fade_path in the browser: revenue, free cash flow, EBIT, EBITDA and
    # enterprise value. Everything else it needs (wacc, roic_t) is already on the
    # row. Only emitted where the model ran, so this costs ~1,600 rows.
    #
    # UNITS: MILLIONS OF THE LISTING CURRENCY, NOT $m. These five come straight
    # off the raw scanner columns (see the `d[...]` assignments below, e.g.
    # enterprise_value_current / total_revenue_ttm), which TradingView serves in
    # whatever currency the line trades in. Only the US is dollars; on the other
    # 19 markets these are KRW/JPY/INR/EUR/... millions. The comment here used to
    # say "$m" and that is what made the trap worth spelling out:
    #
    #   NEVER NET THESE AGAINST `mcap_u` WITHOUT AN FX CONVERSION. `mcap_u` on
    #   this same row IS genuine USD (mcap / _local_per_usd(mkey), line ~1246),
    #   so the two are in different currencies on 19 markets out of 20. Measured
    #   on the live tape: AAPL has dcf_ev / (mcap_u/1e6) = 1.0, while Samsung
    #   (005930.KS) has 1245.2 — the KRW rate. Netting them as if both were USD
    #   millions makes Samsung's net debt ~1,245x too large and its fair value
    #   roughly 400x its share price. engine_valuation_models.py hit exactly this
    #   and converts the OTHER way to stay on this file's units, taking market
    #   cap into local millions (mcap_lm = mcap_u * fx / 1e6).
    #
    # Why they still ship in local currency rather than being converted here:
    # every consumer is a RATIO of these five among THEMSELVES (implied_x, fdep,
    # ev_ebitda, the growth solves), where the currency scalar cancels, and the
    # ◆ Capital aggregate sums them only within one market — one currency per
    # group, since regions map 1:1 to markets. Converting would be the riskier
    # change; the rule above is the cheap one. Anything that mixes them with a
    # USD figure, or sums them across markets, is the bug.
    for k, col in (("dcf_rev", d["revenue"]), ("dcf_fcf", fcf), ("dcf_ebit", d["ebit"]),
                   ("dcf_ebitda", ebitda), ("dcf_ev", ev)):
        out[k] = (col / 1e6).round(1)
    out["dcf_g0"] = d["rev_g"]                   # raw trailing growth, the slider default
    out["fdep"] = pv / ev.where(ev > 0)
    out["implied_x"] = implied_x
    out["implied_g"] = implied_g
    out["g_unbounded"] = g_unbounded
    out["ev_ebitda_now"] = ev / ebitda.where(ebitda > 0)
    out["x_vs_now"] = implied_x - out["ev_ebitda_now"]

    # --- the second inversion: required growth, and the hurdle it sets --------
    # See implied_g0 for what this solves. Two guards, both measured:
    #
    # 1. THIN WACC SPREAD. The terminal multiple is 1/(WACC - g), so a low-beta
    #    name discounting at 6.3% against a 4% bar carries a 43x perpetuity and
    #    solves to NEGATIVE required growth — Coca-Cola prints -8.0%, which is
    #    arithmetically true and economically empty. 369 of 1,639 covered rows
    #    (22.5%) sit inside a 3pp spread. FLAGGED, not nulled: once you know why
    #    KO reads -8% it is informative, and nulling a fifth of the column to
    #    avoid explaining one mechanism is the worse trade.
    # 2. BOUNDARY PEGS. The bisection runs on [-50%, +150%]. A row landing on a
    #    bound did not solve, it ran out of room, so it is nulled rather than
    #    reported at the bound. The bounds were WIDENED from [-20%, +80%] after
    #    measuring what they cost: the tight pair pegged 1,600 of 4,597 solvable
    #    rows at the low end alone, because a 4% terminal bar against a median
    #    8.6% WACC values a NO-growth business at ~22x free cash flow, so every
    #    name yielding more than ~4.6% legitimately solves negative. The wide
    #    pair pegs 300. Beyond -50% the reading has stopped being about the price
    #    and started being about a one-off in TTM free cash flow.
    g0_req = implied_g0(d, wacc, gt, yrs, roic_t)
    out["req_g0"] = 100 * g0_req
    out["g0_thin"] = (wacc - gt < 0.03)
    pegged = (g0_req < -0.4995) | (g0_req > 1.4995)
    out.loc[pegged, "req_g0"] = np.nan
    # WHAT THE PATH COMPOUNDS TO. req_g0 is the schedule's intercept and is kept
    # (the Expectations panel's slider runs on it, and it is the solver's own
    # parameter), but every COMPARISON is made on the CAGR — see _path_cagr.
    out["req_cagr"] = 100 * _path_cagr(g0_req, gt, yrs)
    out.loc[pegged, "req_cagr"] = np.nan
    # HURDLE vs the company's OWN record — the number the desk argues about, now
    # like-for-like on both sides: a seven-year forward CAGR against a trailing
    # multi-year CAGR.
    #
    # THE LADDER, 5y -> 3y -> TTM, and the row records which rung it used, the
    # same way cf_basis / bs_basis already do. Nulling a row for want of five
    # fiscal years would blank exactly the names the column is most interesting
    # on: Sandisk has four years of standalone history and Micron's TTM print of
    # +167% trips the +/-100% guard, so BOTH show an empty Hurdle today. On the
    # ladder they get numbers, and they disagree — Sandisk's price accepts a
    # 25-point slowdown against its 3-year record while Micron's still needs ~10
    # points of acceleration against its 5-year one, because a five-year window
    # averages the memory cycle down to 11.8%.
    #
    # Coverage measured on the US tape: 5y alone 95%, with the ladder 99%.
    base = d["rev_cagr5"]
    basis = pd.Series(np.where(base.notna(), "5y", None), index=d.index, dtype=object)
    for rung, col in (("3y", d["rev_cagr3"]),
                      ("TTM", d["rev_g"].where(d["rev_g"].abs() <= 100))):
        take = base.isna() & col.notna()
        base = base.where(~take, col)
        basis = basis.where(~take, rung)
    # ...and on an FY-basis row (fetch_fundamentals.IS_FY) that last rung IS FY growth.
    if "is_basis" in d.columns:
        basis = basis.mask((basis == "TTM") & (d["is_basis"] == "FY"), "FY")
    out["hurdle"] = out["req_cagr"] - base
    # Kept so the SECTOR hurdle stays "required growth minus the sector's own
    # delivered growth" rather than becoming a third number that contradicts
    # the two it is supposed to be the difference of.
    out["hurdle_base"] = base.where(out["hurdle"].notna())
    out["hurdle_basis"] = basis.where(out["hurdle"].notna())
    # Undefined without positive free cash flow, and nonsense where the required
    # terminal is negative (price already below the explicit PV) or where implied
    # g has crossed WACC. Null beats a confident wrong number.
    # EBITDA must be a real share of revenue before any multiple built on it means
    # anything, and enterprise value must be positive (a deep net-cash company can
    # print a negative EV, which flips the multiple's sign and its meaning).
    thin_ebitda = ~(ebitda > MIN_EBITDA_MARGIN * d["revenue"])
    unreadable = out["ev_ebitda_now"] > MAX_EBITDA_MULT
    out.loc[thin_ebitda | (ev <= 0) | unreadable,
            ["ev_ebitda_now", "implied_x", "x_vs_now"]] = np.nan
    # implied_g no longer needs an `>= wacc` guard — implied_perp_g bisects below
    # a hard ceiling of (WACC - 0.5pp) and nulls anything that finishes on it.
    bad = (fcf <= 0) | fcf.isna() | (ev <= 0) | (tv_req <= 0)
    for c in ["fdep", "implied_x", "implied_g", "x_vs_now"]:
        out.loc[bad, c] = np.nan
    # The flag is only meaningful where the model ran at all.
    out["g_unbounded"] = out["g_unbounded"].where(~bad & out["fdep"].notna()) \
                                           .where(lambda x: x.fillna(False))
    # req_g0 needs LESS than the terminal solve does — it never divides by a
    # residual terminal, so it survives rows where tv_req went negative or
    # implied g crossed WACC. It still needs positive free cash flow (the whole
    # path is a margin applied to revenue) and a positive enterprise value.
    g0_bad = (fcf <= 0) | fcf.isna() | (ev <= 0) | ~(d["revenue"] > 0)
    out.loc[g0_bad, ["req_g0", "req_cagr", "hurdle"]] = np.nan
    out.loc[g0_bad, "hurdle_basis"] = None
    out["hurdle_basis"] = out["hurdle_basis"].where(out["hurdle"].notna())
    # Re-cut AFTER the nulling above, not before it: the base must live on
    # exactly the rows the hurdle survives on, or the sector's weighted base is
    # taken over a wider population than the growth it is subtracted from and
    # the aggregate hurdle stops being the difference of its own two columns.
    out["hurdle_base"] = out["hurdle_base"].where(out["hurdle"].notna())
    # TWO DIFFERENT QUESTIONS, and until 2026-08-30 one answer. The per-company
    # panel cannot run without positive free cash flow — the whole path is a
    # margin applied to revenue — so its inputs used to be nulled alongside the
    # solve. But the SECTOR aggregate sums these levels, and a negative cash
    # flow is a perfectly good addend: dropping it deleted 44 of India's 91
    # Industrials from the sector's reverse DCF, the largest name included.
    # Ship the levels wherever they exist, and gate the PANEL on `dcf_ok`.
    lvl_bad = ~(d["revenue"] > 0) | (ev <= 0) | ev.isna()
    out.loc[lvl_bad, ["dcf_rev", "dcf_fcf", "dcf_ebit", "dcf_ebitda", "dcf_ev",
                      "dcf_g0"]] = np.nan
    out["dcf_ok"] = (~g0_bad & ~lvl_bad).where(~lvl_bad)
    out["g0_thin"] = out["g0_thin"].where(out["req_g0"].notna())
    out["lowconf"] = (out["fdep"] < FDEP_FLOOR).where(out["fdep"].notna())
    return out


def cost_of_debt_q(sec, cik_of, index, debt_scale=None):
    """Cost of debt from the QUARTERLY ladder.

    THE DEBT BASE HAS TO MATCH THE INTEREST (`debt_scale`, 2026-08-23). The
    numerator is an SEC interest-expense concept, which accrues on ALL
    indebtedness — finance leases and short-term borrowings included. The
    denominator is the SEC LongTermDebt family, which is bonds and term loans
    only. Dividing one by the other overstates every filer whose debt is not
    mostly bonds: Microsoft printed 7.73% against a real weighted-average coupon
    near 3%, because $2.4bn of interest on a $128.8bn book was being charged
    against the $40.3bn of it that the LongTermDebt tag captures.
    Measured across 1,785 filers: the full book is a median 1.13x the tagged
    long-term figure, 1.40x at the 75th percentile, 2.35x at the 90th, and more
    than 1.5x on 22% of rows.

    `debt_scale` is that ratio, per row, computed from the scanner's total_debt
    against the newest SEC balance and applied to the bracketing balances. It
    assumes the mix of leases and short-term borrowing held over the measurement
    window, which for a one-quarter accrual is a small assumption; it is FLOORED
    AT 1.0 because the interest accrues on at least the tagged long-term debt, and
    capped so a bad join cannot divide the rate to nothing.

    Two numbers, measured differently on purpose:

    EFFECTIVE — what the whole book costs. Annualise one quarter's interest over
    the average debt across that quarter. A 3-month accrual window means a raise
    can distort at most one quarter instead of smearing across twelve, and the
    quarter chosen is the most recent one where the balance was STABLE
    (|change| < 15%), so the average is a fair base rather than a midpoint
    between two very different balance sheets.

    MARGINAL — what the newest money costs. Find the quarter where debt actually
    jumped, then compare the interest RUN-RATE in a full quarter after the jump
    against a full quarter before it:

        marginal = 4 x (interest_after - interest_before) / (debt_after - debt_before)

    The critical rule is that the "after" quarter must be one the new debt was
    outstanding for ALL of. A raise in the middle of a quarter only accrues part
    of a quarter's interest, and dividing that by the full increase is exactly the
    understatement the annual method suffered from. Where no full post-raise
    quarter has been filed yet the row is NULLED and flagged `cod_pending` — which
    is the honest answer for META, whose April-2026 issue has no clean quarter
    behind it until the September filing.
    """
    eff, marg, basis, stale, pending, drifted = [], [], [], [], [], []
    for i in index:
        c = cik_of.get(i)
        # ordered series of (period, debt) and (period, interest, tag)
        deb = [(q, sec.get(f"qdebt_{q}", {}).get(c)) for q in Q_INST]
        itr = [(q, *(sec.get(f"qint_{q}", {}).get(c) or (None, None))) for q in Q_DUR]
        dmap = {q: v for q, v in deb if v is not None}
        imap = {q: (v, t) for q, v, t in itr if v is not None}
        # a duration CY20xxQn accrues over the balances bracketing it
        # a duration quarter accrues between the two instants bracketing it:
        # CY2025Q2 -> (CY2025Q1I, CY2025Q2I);  CY2026Q1 -> (CY2025Q4I, CY2026Q1I)
        def _bracket(q):
            yr, qn = int(q[2:6]), int(q[-1])
            return (f"CY{yr - 1}Q4I" if qn == 1 else f"CY{yr}Q{qn - 1}I"), f"{q}I"
        bracket = {q: _bracket(q) for q in Q_DUR}

        e = m = b = None
        st = pend = False
        drift = np.nan
        scale = 1.0 if debt_scale is None else float(debt_scale.get(i, 1.0) or 1.0)
        usable = [(q, imap[q][0], dmap.get(bracket[q][0]), dmap.get(bracket[q][1]), imap[q][1])
                  for q in Q_DUR if q in imap]
        usable = [u for u in usable if u[2] and u[3] and u[2] > 0 and u[3] > 0]
        if usable:
            # EFFECTIVE: newest stable quarter, else newest available
            stable = [u for u in usable if abs(u[3] - u[2]) / u[2] < MIN_STABLE_DRIFT]
            pick = (stable or usable)[-1]
            st = not stable
            avg = (pick[2] + pick[3]) / 2 * scale
            e = 100 * 4 * pick[1] / avg
            # HAS THE BOOK MOVED SINCE THE QUARTER THIS WAS RATED ON? `stale`
            # already covers a quarter that was itself unstable, but not the case
            # that broke Meta: a perfectly stable CY2025Q2 rated at 3.2% while the
            # debt went on to triple to $83.7bn by CY2026Q2. The rate is true and
            # describes a book that no longer exists. 340 rows carry a >30% drift
            # with nothing saying so.
            latest = next((dmap[q] for q in reversed(Q_INST) if dmap.get(q)), None)
            if latest and pick[3] > 0:
                drift = (latest - pick[3]) / pick[3]
            b = pick[4]
            # MARGINAL: largest jump, needing a FULL quarter either side of it
            jumps = [(k, u) for k, u in enumerate(usable)
                     if (u[3] - u[2]) / u[2] >= MIN_DEBT_GROWTH]
            if jumps:
                k, u = jumps[-1]                       # most recent material raise
                after = usable[k + 1] if k + 1 < len(usable) else None
                before = usable[k - 1] if k >= 1 else None
                if after is None:
                    pend = True                        # raise too fresh to measure
                elif before is not None and after[4] == before[4]:
                    dd = ((after[2] + after[3]) / 2 - (before[2] + before[3]) / 2) * scale
                    if dd > 0:
                        m = 100 * 4 * (after[1] - before[1]) / dd
        if e is None:
            # No accrual tag quarterly. Fall back to a FULL YEAR of cash interest
            # over the average of the two year-end balances — lumpy coupons wash
            # out over four quarters, but the mid-year-issuance understatement
            # returns, so these rows keep the timing flag.
            ci = sec.get("interest_y0", {}).get(c)
            d0, d1 = dmap.get("CY2025Q4I"), dmap.get("CY2024Q4I")
            if ci and d0 and d1 and (d0 + d1) > 0:
                e = 100 * ci / ((d0 + d1) / 2 * scale)
                b = "InterestPaidNet (annual)"
                st = True
        eff.append(e)
        marg.append(m)
        basis.append(b)
        stale.append(st)
        pending.append(pend)
        drifted.append(drift)
    return (pd.Series(eff, index=index, dtype="float64"),
            pd.Series(marg, index=index, dtype="float64"),
            basis, pd.Series(stale, index=index), pd.Series(pending, index=index),
            pd.Series(drifted, index=index, dtype="float64"))


def _path_cagr(g0, gt, yrs=PROJ_YEARS):
    """What the solved fade path actually COMPOUNDS to, per year.

    `req_g0` is the intercept of the fade schedule, not a rate anyone lives
    through: the first modelled year already sits one step down the line and the
    last is the terminal bar. Reporting the intercept was a real cost, not a
    cosmetic one — Hurdle subtracted it from a REALISED trailing rate, so the
    column was structurally biased demanding by (req_g0 - gt) / yrs, which is
    ~8pp on Sandisk and ~10pp on Nvidia. Measured over the US tape that bias put
    the median Hurdle at +7.7pp against +0.5pp like-for-like and mislabelled 209
    rows (12.6%) as "must accelerate". Closed form for the mean of the path is
    (3/7)g0 + (4/7)gt at seven years; the geometric mean below is what the model
    actually delivers, so it is computed rather than approximated.
    """
    m = pd.Series(1.0, index=g0.index)
    for yr in range(1, MAX_PROJ_YEARS + 1):
        live = yrs >= yr                     # per-row horizon, as _fade_path does
        m = m.where(~live, m * (1 + g0 + (gt - g0) * (yr / yrs)))
    return m ** (1.0 / yrs) - 1


def _rev_history(df):
    """Trailing revenue CAGRs and growth volatility from the fiscal-year array.

    WHY MULTI-YEAR, AND WHY FIVE (measured 2026-08-25 on 9,100 name-origin pairs
    drawn from 20 years of filings for 1,979 US names). Each trailing window was
    scored against the growth the company ACTUALLY delivered over the FOLLOWING
    five years, every window on identical rows:

        window   MAE     Spearman
        1y (TTM) 0.1422  0.178
        3y       0.1093  0.216
        5y       0.1019  0.222   <- ranking peaks here
        7y       0.0976  0.194
        10y      0.0984  0.158

    Two readings. First, ANY multi-year base beats the trailing year by ~40% on
    error, which is the whole reason this function exists. Second, 7y and 10y
    edge 5y on absolute error but are materially worse at RANKING, and Hurdle is
    a comparative column — which names must accelerate against which may slow —
    so ranking is the criterion and it selects five years. That is the empirical
    form of "seven years describes a company that no longer exists".

    THE CYCLICAL HYPOTHESIS DID NOT SURVIVE. Splitting by each name's own
    revenue-growth volatility, a SHORTER window does not help volatile names:
    5y/7y beat 3y for them too (MAE 0.174/0.166 vs 0.187). What is true is that
    for the volatile third NO window has usable ranking power at all (Spearman
    0.014-0.083 against 0.39-0.47 for the steady third), which is why `rev_vol`
    is carried out of here and flagged on the cell rather than being fixed with
    a different lookback.

    EVERY window is optimistic by 1-2pp — trailing growth systematically
    overstates the next five years. That is the deceleration base rate showing
    up as a measurable bias, and it is stated in the column's tooltip.
    """
    if "total_revenue_fy_h" not in df.columns:
        nan = pd.Series(np.nan, index=df.index)
        return nan, nan.copy(), nan.copy()
    c5, c3, vol = [], [], []
    for h in df["total_revenue_fy_h"]:
        if not isinstance(h, (list, tuple)) or len(h) < 2:
            c5.append(np.nan), c3.append(np.nan), vol.append(np.nan)
            continue
        f = [x if isinstance(x, (int, float)) and x and x > 0 else None for x in h]
        def _c(n, f=f):
            return (((f[0] / f[n]) ** (1.0 / n) - 1.0) * 100
                    if len(f) > n and f[0] and f[n] else np.nan)
        c5.append(_c(5))
        c3.append(_c(3))
        # Volatility of the company's OWN growth — the cyclicality read.
        # CAPPED AT THE LAST TEN YEARS, and the cap is load-bearing. Run over the
        # full 20-year array it flags companies for hypergrowth they left behind
        # a decade ago: Meta reads 0.462 on its whole history (2008-2012 revenue
        # went 272m -> 3.7bn) against 0.153 on the last ten, and Incyte 0.613
        # against 0.116. Both were being marked as unpredictable cyclicals on the
        # strength of their startup years. Ten observations is also enough for a
        # stable dispersion. The cap moves the flag on 328 US names, and it moves
        # them the right way — Wolfspeed and Broadcom come IN, Meta and Incyte go
        # out.
        ys = [f[i] / f[i + 1] - 1 for i in range(len(f) - 1) if f[i] and f[i + 1]]
        ys = [y for y in ys if -0.9 < y < 3][:10]
        vol.append(float(np.std(ys)) if len(ys) >= 5 else np.nan)
    return (pd.Series(c5, index=df.index), pd.Series(c3, index=df.index),
            pd.Series(vol, index=df.index))


def derive(df, sec, cik_by_sym, rf, mkey="US"):
    n = lambda c: pd.to_numeric(df[c], errors="coerce")     # noqa: E731
    d = pd.DataFrame(index=df.index)

    # TTM/FQ preferred, last full FISCAL YEAR as fallback, and the row records
    # which it used. Without this India is unusable here: free_cash_flow_ttm is
    # 1.3% populated against 99.5% annual, and the reverse DCF has no input at
    # all without free cash flow.
    v, from_fy = {}, {}
    for canon, ttm_col, fy_col in FALLBACK:
        a, b = n(ttm_col), n(fy_col)
        v[canon] = a.fillna(b)
        from_fy[canon] = a.isna() & b.notna()

    # Cap moved to the served close (fetch_fundamentals.fresh_cap, 2026-10-28):
    # TradingView strikes market_cap_basic, and EV with it, on an earlier close
    # for most non-US rows. EV moves by the cap's change. Same numbers as the
    # Fundamentals face, so size and multiples agree across the two.
    d["close"] = n("close")
    d["mcap"], _ = fresh_cap(df, mkey)
    # INCOME STATEMENT: TTM, or the WHOLE last FY where TradingView serves no TTM
    # statement at all (fetch_fundamentals.IS_FY — one switch for both faces).
    is_fy, inc = income_statement(n, VAL_IS)
    d["ev"] = n("enterprise_value_current") + (d["mcap"] - n("market_cap_basic"))
    d["revenue"] = inc["rev"]
    d["ebitda"], d["ebit"] = inc["ebitda"], inc["ebit"]
    d["fcf"], d["ni"] = v["fcf"], inc["ni"]
    d["ocf"], d["capex"] = v["ocf"], v["capex"]
    d["assets"], d["equity"] = v["assets"], v["equity"]
    d["debt"], d["goodwill"] = v["debt"], v["goodwill"]
    d["beta5"] = n("beta_5_year")
    d["beta1"] = n("beta_1_year")
    # the universe's sector, for wacc_beta()'s peer pool (not shipped)
    d["_peer"] = df["_sector"] if "_sector" in df.columns else None
    # On an FY-basis row the WHOLE statement is the last fiscal year, its growth
    # included: FY revenue over the year before, the same figure the Fundamentals
    # face shows as rev_g. Leaving it null would hand the DCF its 5% default g0
    # and count the row as 0% growth in the sector's own_g (rev_g.fillna(0)).
    d["rev_g"] = n("total_revenue_yoy_growth_ttm").mask(
        is_fy, n("total_revenue_yoy_growth_fy"))
    # The trailing bases Hurdle compares against. Not routed through n(): the
    # fiscal history is an ARRAY column, which to_numeric would silently null.
    d["rev_cagr5"], d["rev_cagr3"], d["rev_vol"] = _rev_history(df)
    # Per-market model constants, carried per ROW so every downstream function
    # keeps working unchanged once the eight markets are concatenated.
    d["market"] = mkey
    d["tax"] = markets.tax(mkey)
    # ONE CURRENCY for size. Every ratio on this face is currency-free, but
    # the WEIGHT under a sector aggregate is not: without this, Tokyo would
    # outweigh New York by the yen.
    d["mcap_u"] = d["mcap"] / _local_per_usd(mkey)
    d["gbar"] = markets.terminal_bar(rf)
    d["cf_basis"] = np.where(from_fy["fcf"], "FY", "TTM")
    d["is_basis"] = pd.Series(np.where(is_fy, "FY", None), index=d.index,
                              dtype=object)
    d["bs_basis"] = np.where(
        pd.concat([from_fy[k] for k in ("assets", "equity", "debt")],
                  axis=1).any(axis=1), "FY", "Q")

    # --- earnings quality, all from TradingView (fresh) -------------------
    # Sloan's accrual anomaly: profit the cash flow statement does not confirm.
    # Sign convention: POSITIVE = more accrual, which is the bad direction.
    d["accruals"] = 100 * (d["ni"] - d["ocf"]) / d["assets"].where(d["assets"] > 0)
    d["ni_less_ocf"] = (d["ni"] - d["ocf"]).where(d["accruals"].notna())
    d["accr_assets"] = d["assets"].where(d["accruals"].notna() & (d["assets"] > 0))
    # COMPUTED HERE, not taken from the vendor field. TradingView serves
    # asset_turnover_current, but on SanDisk it reads 1.141 against 0.900 from the
    # disclosed revenue and total assets — the vendor is using a different
    # (undocumented) asset base, probably a period average. A column whose tooltip
    # says "revenue divided by total assets" must actually be that, or the number
    # cannot be audited against the balance sheet the rest of this tab shows.
    # Period-end assets are used because that is what a single snapshot call
    # exposes; the tooltip says so.
    #
    # ROA WAS DROPPED ALONGSIDE IT (2026-08-23). Return on assets rank-correlated
    # +0.800 with ROIC-WACC on this same face, +0.828 with the sibling face's ROIC
    # and +0.893 with its ROE — three returns-on-capital columns across two faces
    # of one tab. Strip ROIC-WACC out of it and the residual correlates +0.44 with
    # accruals and +0.31 with equity/assets, i.e. whatever ROA added beyond the
    # spread was already on the row twice more.
    d["asset_turn"] = d["revenue"] / d["assets"].where(d["assets"] > 0)
    d["goodwill_pct"] = 100 * d["goodwill"] / d["assets"].where(d["assets"] > 0)
    # Equity ÷ assets — deliberately NOT masked for Financials. Almost every other
    # leverage measure here is nulled for banks because debt is their business, which
    # left the sector with barely any columns. This one is the measure banks are
    # actually regulated on (a capital ratio in all but name), and it reads sensibly
    # for an industrial too: how much of the balance sheet is owned outright.
    d["equity_assets"] = 100 * d["equity"] / d["assets"].where(d["assets"] > 0)
    d["capex_int"] = 100 * d["capex"].abs() / d["revenue"].where(d["revenue"] > 0)
    d["capex_abs"] = d["capex"].abs().where(d["capex_int"].notna())
    # RETURN ON INVESTED CAPITAL — the SAME function ▦ Fundamentals displays, so
    # the two faces of this tab cannot print different returns for one company.
    # Defined in fetch_us_fundamentals (this module already imports from there);
    # see the block above roic_net for why it is computed rather than taken from
    # the vendor and why it is net of cash. Fractions here, percent there.
    d["roic"] = roic_net(d["mcap"], d["ev"], d["debt"], d["equity"], d["ebit"],
                         d["assets"], markets.tax(mkey)) / 100
    d["ocf_ebitda"] = d["ocf"] / d["ebitda"].where(d["ebitda"] > 0)

    # --- SEC block --------------------------------------------------------
    # cik_by_sym is ALREADY ticker -> CIK (cik_by_ticker()). It used to arrive
    # CIK-keyed and get inverted right here, which silently threw away every
    # ticker but the last for the 18% of CIKs that list more than one — see
    # cik_by_ticker() for what that cost.
    cik_of = {i: cik_by_sym.get(sym) for i, sym in zip(df.index, df["_sym"])}
    S = lambda slot: pd.Series(                                    # noqa: E731
        [sec.get(slot, {}).get(cik_of[i]) for i in d.index], index=d.index,
        dtype="float64")

    ar, inv_bal = S("ar_cur"), S("inv_cur")
    rev_y, cogs_y = S("revenue_y0"), S("cogs_y0")
    sbc_y0, ocf_y0 = S("sbc_y0"), S("ocf_y0")
    proceeds = S("proceeds_y0")

    # WORKING-CAPITAL DAYS, with the same denominator guards every other ratio on
    # this face carries. Ungated, DIO printed 135,087 days for Caterpillar: its
    # CostOfGoodsAndServicesSold frame returns $49m against $67.6bn of revenue,
    # because the filer books cost of sales under a concept neither that tag nor
    # the CostOfRevenue fallback catches. Requiring the cost base to be a real
    # share of revenue removes that class outright (max 135,087 -> 4,672 days) and
    # the day caps take the rest, which are micro-caps where the ratio is arithmetic
    # rather than information. A year of unpaid sales, or three years of inventory,
    # is already the extreme end of anything readable.
    MIN_COGS_REV, MAX_DSO, MAX_DIO = 0.10, 365, 1095
    d["dso"] = (365 * ar / rev_y.where(rev_y > 0)).clip(upper=None)
    d.loc[d["dso"] > MAX_DSO, "dso"] = np.nan
    # The two LEVELS behind that ratio, kept so a sector's DSO can be total
    # receivables over total revenue rather than the average of members' ratios
    # — India Industrials read 120.6 days as a mean against 125.7 Sum/Sum.
    d["dso_rev"] = rev_y.where(rev_y > 0).fillna(
        d["revenue"].where(d["revenue"] > 0))
    thin_cogs = ~(cogs_y > MIN_COGS_REV * rev_y.where(rev_y > 0))
    d["dio"] = 365 * inv_bal / cogs_y.where(cogs_y > 0)
    d.loc[thin_cogs | (d["dio"] > MAX_DIO), "dio"] = np.nan
    # TWO VIEWS OF STOCK COMPENSATION, cut from three on 2026-08-23 after measuring
    # what the third actually added. The two kept are near-orthogonal (Spearman
    # -0.31), which is the test a second column has to pass:
    #  * sbc_rev  — share of revenue. Bounded, always defined, sector-comparable.
    #               This is the PRIMARY read. INTENSITY: how much of the business
    #               is being paid for in your equity.
    #  * fcf_sbc_yield — free cash flow LESS stock comp, over market cap. FCF adds
    #               SBC back as a non-cash item, so headline FCF overstates what an
    #               owner actually keeps by exactly the SBC figure. This subtracts it
    #               again. Deliberately not a copy of the Fundamentals face's FCF
    #               yield — it is the number SBC actually damages.
    #
    # DROPPED: sbc_ocf, share of operating cash flow. It asked the sharper-sounding
    # question ("how much of the cash this business threw off only exists because
    # staff were paid in your equity") and measured, on 2026-08-23, as a third
    # column for the first column's idea: Spearman 0.82 against sbc_rev raw, 0.79
    # on within-sector percentiles, and 70% of its rank variance explained by the
    # other two together. It also cost coverage and readability — it needs OCF above
    # 5% of revenue, so it was live on 1,727 rows against sbc_rev's 2,164 (it
    # rescued 11 rows sbc_rev could not price and lost 448), and its unbounded
    # denominator printed 1,356% / 752% / 544% at the top, which is the same
    # division-by-almost-nothing that MAX_EBITDA_MULT exists to stop. Worst for the
    # cohort this dashboard actually follows: RXRX, CYTK, NTLA and JOBY all have a
    # clean sbc_rev and no sbc_ocf at all, because a company burning cash has no
    # denominator. The consequence it was there to catch — comp eating the owner's
    # return — is what fcf_sbc_yield measures directly and on a bounded scale.
    # ONE SOURCE, ONE PERIOD (2026-08-23). This was SEC FY2025 stock comp over
    # TradingView TTM revenue — a ratio whose numerator and denominator came from
    # different providers AND different windows, so it understated every company
    # that grew in between: median -4.6%, and 10% of rows off by more than 25%.
    # Both halves now come from the same SEC annual filing. That makes it a FY2025
    # ratio sitting beside fresh TradingView columns, which is the same vintage
    # DSO and DIO already carry and is stated in the tooltip rather than hidden —
    # a stale ratio you can reconcile beats a current one you cannot.
    d["sbc_rev"] = 100 * sbc_y0 / rev_y.where(rev_y > MIN_REV_FOR_SBC)
    d["fcf_sbc_yield"] = 100 * (d["fcf"] - sbc_y0) / d["mcap"].where(d["mcap"] > 0)

    # --- cost of debt (quarterly; see cost_of_debt_q) ---------------------
    # See cost_of_debt_q: the SEC LongTermDebt tag under-counts what the interest
    # concept actually accrues on, so the denominator is scaled to the full book.
    sec_debt = pd.Series([next((sec.get(f"qdebt_{q}", {}).get(cik_of[i])
                                for q in reversed(Q_INST)
                                if sec.get(f"qdebt_{q}", {}).get(cik_of[i])), np.nan)
                          for i in d.index], index=d.index, dtype="float64")
    scale = (d["debt"].clip(lower=0) / sec_debt.where(sec_debt > 0)).clip(1.0, 4.0)
    e, m, b, st, pend, drift = cost_of_debt_q(sec, cik_of, d.index, scale.fillna(1.0))
    d["cod_eff"], d["cod_marg"], d["cod_basis"] = e, m, b
    d["cod_timing"] = st.where(e.notna())          # rated on a non-stable quarter
    d["cod_pending"] = pend.where(pend)            # raise too recent to measure yet
    # The rate is accurate for the book it was measured on; this says that book has
    # since moved. 25% is the threshold: below it the blend barely shifts, above it
    # the rate is describing a balance sheet that no longer exists.
    d["cod_drift"] = (100 * drift).where(drift.abs() > 0.25).where(e.notna())

    # NET NEW BORROWING off the same QUARTERLY ladder the cost columns use, so the
    # two sit at one vintage. Net, not gross issuance — the change in the book.
    # CHANGE IN THE DEBT BOOK over four quarters, as a share of market cap.
    # Both ends COALESCE BACKWARDS through the ladder. The previous version built
    # a fallback for the old end and then overwrote it on the very next line, and
    # pinned the new end to CY2026Q2I with no fallback at all — so a filer that
    # had not yet filed that instant returned nothing even though the quarter
    # before it was sitting in the cache (2,369 filers at Q2 against 2,572 at Q1).
    def _ladder(periods):
        out = pd.Series(np.nan, index=d.index, dtype="float64")
        for q in periods:                        # later periods win, earlier fill in
            col = pd.Series([sec.get(f"qdebt_{q}", {}).get(cik_of[i]) for i in d.index],
                            index=d.index, dtype="float64")
            out = col.where(col.notna(), out)
        return out
    # Newest available balance, and the newest balance at least four quarters back.
    dnew = _ladder(Q_INST)
    dold = _ladder(Q_INST[:max(1, len(Q_INST) - 4)])
    # NEGATIVES ARE KEPT. The old version nulled anything <= 0 so the column could
    # only ever show borrowing, which made deleveraging — the other half of the
    # credit story, and the good half — indistinguishable from missing data.
    d["debt_raised_pct"] = 100 * (dnew - dold) / d["mcap"].where(d["mcap"] > 0)

    # Cost-of-debt ratios are rounding noise on a company with token debt, and
    # a rate above 30% or below 1% means the tags did not line up rather than a
    # distressed issuer. Both are dropped instead of shown.
    # Ratios on a company with token debt are rounding noise, and a rate outside
    # 1-30% means the two tags did not line up rather than a distressed issuer.
    # Rates and the spread need DIFFERENT bounds - a spread is legitimately
    # negative when a company refinances cheaper, which the old single test
    # silently deleted.
    thin = (d["debt"] / d["assets"].where(d["assets"] > 0)) < MIN_DEBT_ASSETS
    for c in ("cod_eff", "cod_marg"):
        d.loc[thin | ~d[c].between(1, 30), c] = np.nan
    d["cod_spread"] = d["cod_marg"] - d["cod_eff"]      # recompute after cleaning
    d.loc[~d["cod_spread"].between(-15, 15), "cod_spread"] = np.nan

    # --- the non-US credit + working-capital half -------------------------
    # Everything above needs SEC XBRL and therefore stops at the US border. The
    # three columns below have a TradingView equivalent that does not, and it
    # was VALIDATED before being trusted: across 1,221 paired US names,
    # effective_interest_rate_on_debt_fy sat a median +0.12pp from this file's
    # own SEC-derived rate (IQR -0.39 to +0.68pp), with the same small positive
    # bias under all five SEC interest tags.
    #
    # FILL, NEVER OVERWRITE. On US rows the SEC figure already stands and this
    # only reaches names it could not price; elsewhere it is the whole column.
    # `cod_basis` keeps saying which source each row used, so the two bases are
    # never silently blended.
    tv_cod = n("effective_interest_rate_on_debt_fy")
    tv_cod = tv_cod.where(tv_cod.between(1, 30) & ~thin)
    filled = d["cod_eff"].isna() & tv_cod.notna()
    d["cod_eff"] = d["cod_eff"].fillna(tv_cod)
    d.loc[filled, "cod_basis"] = "TV effective (annual)"

    # Days = 365 / turnover. Same caps as the SEC path, and the same argument:
    # a year of unpaid sales or three years of inventory is already the extreme
    # end of anything readable, and past it the ratio is arithmetic not information.
    rt, it = n("receivables_turnover_fy"), n("invent_turnover_fy")
    d["dso"] = d["dso"].fillna((365 / rt.where(rt > 0)).where(lambda x: x <= MAX_DSO))
    # The receivables BALANCE implied by the finished ratio, so a sector's DSO
    # can be total receivables over total revenue. Backed out rather than read
    # directly because most of the tape gets its DSO from a turnover ratio and
    # carries no balance at all — and the average of members' ratios read 120
    # days on India Industrials against a true 74.
    d["receivables"] = (d["dso"] * d["dso_rev"] / 365).where(d["dso"].notna())
    d["dio"] = d["dio"].fillna((365 / it.where(it > 0)).where(lambda x: x <= MAX_DIO))

    # SBC has NO TradingView field on any market endpoint (probed: no
    # `stock_based`, `share_based` or `compensation` column exists in the 3,771
    # -field catalogue). sbc_rev and fcf_sbc_yield stay US-only rather than being
    # approximated from something that is not stock compensation.

    d = pd.concat([d, reverse_dcf(d, rf, mkey)], axis=1)
    # The model consumes ROIC as a fraction; every other column on this face is in
    # display units. Convert once, here, after reverse_dcf has had it.
    d["roic"] = 100 * d["roic"]
    return d


def mask_by_sector(d):
    bad = d["sector"].isin(MASK_SECTORS)
    for f in MASKED:
        if f in d.columns:
            d.loc[bad, f] = np.nan
    return d


def pct_ranks(d):
    """Within SECTOR x MARKET percentile, 0-100, 100 = most attractive. Same
    convention as fundamentals.json so the two merge into one visual language.

    POOLED PER MARKET, not globally, for the reason the sibling face documents
    at length: median P/B inside Health Care is 1.61 in Japan against 6.51 in
    India, so one pooled rank would shade a country rather than a company. That
    matters more here than there — a cost of capital is a LOCAL number, and
    ranking an Indian WACC built on a 6.85% risk-free rate against a Japanese
    one built on 2.88% would rank sovereign yields, not companies."""
    for f, hi in PCT_FIELDS.items():
        if f not in d.columns:
            continue
        col = pd.Series(np.nan, index=d.index)
        for _, idx in d.groupby(["market", "sector"]).groups.items():
            s = d.loc[idx, f]
            if s.notna().sum() < MIN_SECTOR_N:
                continue
            col.loc[idx] = s.rank(pct=True, ascending=hi) * 100
        d[f + "_p"] = col.round(1)
    return d


def verdict(d):
    """One column that reads the other twenty. Deliberately conservative: a row
    that is not clearly one of these stays neutral rather than being forced into
    a bucket to make the column look busy."""
    v = pd.Series(None, index=d.index, dtype=object)
    # Reads implied_g against the terminal bar directly now that g_gap is gone —
    # g_gap was that subtraction and nothing else (Spearman 1.000 against implied_g,
    # identical percentiles on 100.0% of rows), so dropping it changes no logic.
    unbounded = d["g_unbounded"].fillna(False).astype(bool)
    bar = d["gbar"] if "gbar" in d.columns else TERMINAL_G_BAR
    demanding = (d["implied_g"] > bar) | unbounded
    cheap = (d["implied_g"] <= bar) & ~unbounded
    quality = (d["accruals"] < 0) | (d["ocf_ebitda"] > 0.8)
    # Two independent credit reads, because the sharper one is also the rarest.
    # A widening SPREAD is the better signal but exists for only ~80 names (it needs
    # a measurable recent raise); firing the verdict on that alone lit 6 rows out of
    # 3,506, which is decoration rather than a screen. Paying bottom-decile funding
    # cost WITHIN YOUR OWN SECTOR is the weaker but far better-covered read (1,233
    # names) and says something similar: lenders price this balance sheet worse than
    # its peers'. cod_eff_p is oriented 100 = cheapest, so the expensive tail is low.
    credit_warn = (d["cod_spread"] > 1.5) | (d["cod_eff_p"] < 10)
    v[cheap & quality] = "priced_low"
    v[demanding] = "demanding"
    v[demanding & (d["fdep"] < FDEP_FLOOR)] = "terminal_bet"
    # BURNS_CAPITAL OUTRANKS PRICED_LOW (2026-08-23). Measured before this line
    # existed: 26% of the rows chipped `priced_low` earned a return on capital BELOW
    # their own cost of capital. "The price demands little growth" is a true read on
    # those names and also beside the point — growth there SUBTRACTS value, so an
    # undemanding price is not an opportunity, it is the market being right. The chip
    # now distinguishes the two instead of showing only the first.
    v[cheap & quality & (d["roic_spread"] < 0)] = "burns_capital"
    # CREDIT IS A SEPARATE OPINION, so it stops overwriting one. It used to win
    # precedence outright, clobbering a more specific verdict on 68 of 125 rows (35
    # priced_low, 30 terminal_bet) — and 108 of those 125 fired on cod_eff_p < 10
    # alone, a within-sector decile that by construction lights ~10% of covered rows,
    # computed off a rate whose numerator and denominator do not use the same
    # definition of debt. It now fills only rows with no other read, and the boolean
    # rides alongside every row so nothing is lost.
    v[credit_warn.fillna(False) & v.isna()] = "credit_warn"
    return v, credit_warn.fillna(False)


ROW_FIELDS = ["mcap_u", "accruals", "asset_turn", "goodwill_pct", "capex_int",
              "ocf_ebitda", "sbc_rev", "fcf_sbc_yield", "equity_assets",
              "dso", "dio",
              "cod_eff", "cod_marg", "cod_spread", "cod_drift", "debt_raised_pct",
              "wacc", "coe", "wacc_alt", "beta5", "beta1", "beta_src", "beta_used",
              "beta_dis", "fdep",
              "roic", "roic_t", "roic_spread", "credit_flag",
              "implied_x", "implied_g", "g_unbounded", "req_g0", "req_cagr",
              "hurdle", "hurdle_basis", "rev_vol_hi", "g0_thin",
              "dcf_rev", "dcf_fcf", "dcf_ebit", "dcf_ebitda", "dcf_ev", "dcf_g0", "dcf_ok",
              "ev_ebitda_now", "x_vs_now", "lowconf", "cod_basis", "cod_timing", "cod_pending", "vdict",
              # multi-market provenance: which market's constants priced this
              # row, and whether its cash-flow / balance-sheet half is annual.
              "market", "cf_basis", "bs_basis", "is_basis", "gbar"]


# HOW EACH SUMMED COLUMN SCALES on an A+H class line (share_classes.weighted_view).
# Caps by w_cap; levels by w_lvl; `ev` (LOCAL currency, like `mcap`) as class cap
# + the class's share of net debt. Every column sector_rows() and _agg_dcf() sum
# or weight by is on one of these lists; everything else they read is a rate.
AGG_CAP_COLS = ("mcap_u", "mcap")
AGG_LVL_COLS = ("revenue", "fcf", "ebit", "ebitda", "capex_abs", "receivables",
                "dso_rev", "ni_less_ocf", "accr_assets")
# fill_from_twin() for a split line's missing inputs, all in LOCAL currency (the
# dcf_* block in local millions): the summed levels, the panel's level block, and
# the two rates the sector solve reads off each row.
TWIN_LVL_COLS = AGG_LVL_COLS + ("dcf_rev", "dcf_fcf", "dcf_ebit", "dcf_ebitda")
TWIN_RATE_COLS = ("roic", "rev_g", "dcf_g0")


def _wmean(g, col, scale=1.0):
    """Cap-weighted arithmetic mean of a RATE. Every capital column here is a
    rate (a discount rate, a required growth rate, a spread), and the weighted
    mean of a rate is the rate of the weighted portfolio — unlike a multiple,
    which has to be aggregated as Sum(numerator)/Sum(denominator)."""
    if col not in g.columns:
        return None
    m = g[col].notna() & g["mcap_u"].notna() & (g["mcap_u"] > 0)
    if not m.any():
        return None
    w = g.loc[m, "mcap_u"]
    tot = float(w.sum())
    if tot <= 0:
        return None
    val = scale * float((g.loc[m, col] * w).sum()) / tot
    return round(val, 2) if np.isfinite(val) else None


def _wshare(g, test):
    """Cap-weighted breadth: share of testable sector cap that passes."""
    have = test.notna() & g["mcap_u"].notna() & (g["mcap_u"] > 0)
    if not have.any():
        return None
    base = float(g.loc[have, "mcap_u"].sum())
    if base <= 0:
        return None
    hit = float(g.loc[have & test.fillna(False).astype(bool), "mcap_u"].sum())
    return round(100 * hit / base, 1)


def _agg_dcf(g, mkey, rf):
    """THE SECTOR AS ONE COMPANY — the reverse DCF run ONCE on summed levels.

    Replaces a cap-weighted mean of per-company solves, which was wrong twice
    over. First, a mean of solved rates is not the rate of the aggregate: every
    multiple elsewhere on this platform is already Sum(numerator)/Sum(denominator)
    for exactly that reason, and the mean-of-ratios form has no upper bound, so
    one Indian capital-goods name at 98x EBITDA pulled its sector's EV/EBITDA to
    35.0x against a true 25.8x. Second, and worse, a per-company solve REQUIRES
    POSITIVE FREE CASH FLOW, so it silently selects its own population — 44 of
    India's 91 Industrials had no solve, including the sector's largest name, and
    the column presented a 62%-of-cap figure as the sector. Summing first has no
    such gap: negative cash flow is a negative addend, not a missing row.

    Everything here is in the market's own currency, which is safe because a
    sector row never spans two markets. Returns {} where the synthetic company
    is not a coherent object.
    """
    sec = g["sector"].iloc[0] if "sector" in g.columns and len(g) else None
    if sec in MASK_SECTORS:
        return {}
    need = ["ev", "revenue", "fcf", "ebit", "ebitda"]
    if any(c not in g.columns for c in need):
        return {}
    m = g[need].notna().all(axis=1) & (g["ev"] > 0)
    if m.sum() < 3:
        return {}
    q = g.loc[m]
    cap = float(q["mcap_u"].sum()) if q["mcap_u"].notna().any() else 0.0
    tot_cap = float(g["mcap_u"].sum()) if g["mcap_u"].notna().any() else 0.0

    # Weight the RATES, sum the LEVELS. A discount rate really is the rate of
    # the cap-weighted portfolio; a cash flow is not.
    w = q["mcap_u"].fillna(0.0)
    if float(w.sum()) <= 0:
        return {}
    wavg = lambda c: float((q[c] * w).sum() / w.sum())            # noqa: E731

    A = pd.DataFrame({
        "ev": [float(q["ev"].sum())], "revenue": [float(q["revenue"].sum())],
        "fcf": [float(q["fcf"].sum())], "ebit": [float(q["ebit"].sum())],
        "ebitda": [float(q["ebitda"].sum())], "tax": [markets.tax(mkey)],
    })
    wacc = pd.Series([wavg("wacc")])
    if not np.isfinite(wacc[0]) or wacc[0] <= 0:
        return {}
    gt = terminal_g(wacc, markets.terminal_bar(rf))
    yrs = pd.Series([float(PROJ_YEARS)])
    # Return on capital for the terminal, taken Sum/Sum: total NOPAT over total
    # invested capital, never the average of the members' returns.
    # NOTE THE UNITS. d["roic"] is converted to a PERCENT before sector_rows
    # runs; terminal_roic wants the fraction, and feeding it 19.1 instead of
    # 0.191 makes the terminal reinvestment haircut vanish and understates
    # required growth by several points.
    roic_pct = wavg("roic") if "roic" in q.columns and q["roic"].notna().any() else np.nan
    roic_t = terminal_roic(pd.Series([roic_pct / 100.0]), wacc)

    out = {}
    ebitda_tot = A["ebitda"][0]
    out["cov_agg"] = round(100 * cap / tot_cap, 1) if tot_cap else None
    out["n_agg"] = int(m.sum())
    out["wt_ev_ebitda"] = (round(A["ev"][0] / ebitda_tot, 2)
                           if ebitda_tot > 0 else None)

    # --- inversion one: hold growth at the sector's own, solve the terminal ---
    rev_prev = float((q["revenue"] / (1 + q["rev_g"].fillna(0) / 100)).sum()) \
        if "rev_g" in q.columns else np.nan
    own_g = (A["revenue"][0] / rev_prev - 1) if rev_prev and rev_prev > 0 else 0.05
    g0 = pd.Series([float(np.clip(own_g, FADE_FLOOR, FADE_CAP))])
    pv, f, fade = _fade_path(A, g0, wacc, gt, yrs)
    disc_n = 1 / (1 + wacc) ** (yrs - 0.5)
    tv_req = (A["ev"] - pv) / disc_n
    ebitda_n = ebitda_tot * fade
    out["wt_fdep"] = _r(100 * pv[0] / A["ev"][0], 1)
    ix = (tv_req * (1 + wacc) ** 0.5 / ebitda_n).where(ebitda_n > 0)
    out["wt_implied_x"] = _r(ix[0], 2)
    ig, unb = implied_perp_g(tv_req, f, wacc, roic_t)
    out["wt_perp_g"] = _r(100 * ig[0], 2)
    out["wt_perp_unbounded"] = bool(unb.iloc[0]) if len(unb) else False
    out["wt_x_vs_now"] = (None if out["wt_implied_x"] is None or out["wt_ev_ebitda"] is None
                          else round(out["wt_implied_x"] - out["wt_ev_ebitda"], 2))

    # --- inversion two: hold the terminal at the bar, solve the growth -------
    gq = implied_g0(A, wacc, gt, yrs, roic_t)[0]
    if -0.4995 < gq < 1.4995:
        out["wt_req_g0"] = _r(100 * gq, 2)
        out["wt_req_cagr"] = _r(100 * _path_cagr(pd.Series([gq]), gt, yrs)[0], 2)
    else:
        out["wt_req_g0"] = out["wt_req_cagr"] = None
    out["_wacc_agg"] = _r(100 * wacc[0], 2)
    out["_roic_agg"] = _r(roic_pct, 2)
    return out


def _r(v, nd=2):
    """Round, but return None for anything that is not a finite number."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, nd) if np.isfinite(v) else None


def sector_rows(d, rf_all=None):
    """Per-sector aggregate — what turns the toggle into a rotation READ.

    TWO FACES, and the board picks one.

    med_*  MEDIANS, equal weight. What the TYPICAL company in the sector looks
           like — the right answer to "what am I likely to find if I open a
           name here", and immune to a megacap.

    wt_*   CAP-WEIGHTED. What the sector looks like as a portfolio, i.e. what
           you are actually exposed to if you own it. Every column on this face
           is a RATE, so the cap-weighted arithmetic mean is the correct
           estimator — with two exceptions handled properly: EV/EBITDA and the
           implied exit multiple are MULTIPLES, and are aggregated as
           Sum(EV)/Sum(EBITDA) rather than averaged, because an average of
           multiples is dragged up without limit by the smallest denominator.
           Breadth becomes the share of sector CAP passing the test.

    Breadth columns matter more than either median here, because "is this
    sector broadly priced for perfection" is a different question from "what is
    the middle name priced at".
    """
    out = []
    for (mkt, sec), g in d.groupby(["market", "sector"]):
        if not sec:
            continue
        med = lambda c: (None if g[c].notna().sum() < 3            # noqa: E731
                         else round(float(g[c].median()), 2))
        share = lambda m: (None if m.notna().sum() < 3             # noqa: E731
                           else round(100 * float(m.mean(skipna=True)), 1))
        _cap = g["mcap_u"]
        cap = float(_cap.sum()) if _cap.notna().any() else 0.0

        def _aggx_any(num, den, scale=1.0):
            """Sum(num)/Sum(den) for a ratio that is NOT EV-based, so it stays
            meaningful for banks and REITs and carries no structural mask."""
            if num not in g.columns or den not in g.columns:
                return None
            m2 = g[num].notna() & g[den].notna() & (g[den] > 0)
            if m2.sum() < 3:
                return None
            dn = float(g.loc[m2, den].sum())
            if dn <= 0:
                return None
            v = scale * float(g.loc[m2, num].sum()) / dn
            return round(v, 2) if np.isfinite(v) else None

        def _aggx(num, den):
            # Same structural mask the ratio columns carry: for a bank or a
            # REIT, enterprise value is not a meaningful quantity, and summing
            # it across the sector does not make it one.
            if sec in MASK_SECTORS or num not in g.columns or den not in g.columns:
                return None
            m = g[num].notna() & g[den].notna() & (g[den] > 0)
            if not m.any():
                return None
            dn = float(g.loc[m, den].sum())
            if dn <= 0:
                return None
            v = float(g.loc[m, num].sum()) / dn
            return round(v, 2) if np.isfinite(v) else None

        out.append({
            "market": mkt, "sector": sec, "n": int(len(g)),
            "cap": int(cap) if cap else None,
            "med_implied_x": med("implied_x"),
            "med_ev_ebitda": med("ev_ebitda_now"),
            "med_x_vs_now": med("x_vs_now"),
            "med_perp_g": (None if g["implied_g"].notna().sum() < 3
                           else round(float(g["implied_g"].median()) * 100, 2)),
            "med_roic_spread": med("roic_spread"),
            "med_fdep": (None if g["fdep"].notna().sum() < 3
                         else round(float(g["fdep"].median()) * 100, 1)),
            "med_wacc": (None if g["wacc"].notna().sum() < 3
                         else round(float(g["wacc"].median()) * 100, 2)),
            "med_req_g0": med("req_g0"),
            "med_req_cagr": med("req_cagr"),
            "med_hurdle": med("hurdle"),
            "med_accruals": med("accruals"),
            "med_sbc_rev": med("sbc_rev"),
            "med_cod_eff": med("cod_eff"),
            "med_dso": med("dso"),
            "med_capex_int": med("capex_int"),
            "pct_demanding": share((g["implied_g"] > g["gbar"])
                                   | g["g_unbounded"].fillna(False).astype(bool)),
            "pct_burns": share(g["roic_spread"] < 0),
            "pct_must_accelerate": share(g["hurdle"] > 0),
            "pct_lowconf": share(g["fdep"] < FDEP_FLOOR),
            "pct_accrual_pos": share(g["accruals"] > 0),
            # --- cap-weighted face ---------------------------------------
            # SOLVED COLUMNS: one reverse DCF on the sector's summed levels,
            # merged in below. WACC, CoD and the hurdle BASE stay cap-weighted
            # means — a rate really is the rate of the weighted portfolio.
            "wt_wacc": _wmean(g, "wacc", 100),
            # RATIOS, taken Sum/Sum rather than as a mean of members' ratios,
            # on the same rule as every multiple elsewhere on the platform.
            "wt_accruals": _aggx_any("ni_less_ocf", "accr_assets", 100),
            "wt_sbc_rev": _wmean(g, "sbc_rev"),
            "wt_cod_eff": _wmean(g, "cod_eff"),
            "wt_dso": _aggx_any("receivables", "dso_rev", 365),
            "wt_capex_int": _aggx_any("capex_abs", "revenue", 100),
            "wt_demanding": _wshare(g, (g["implied_g"] > g["gbar"])
                                    | g["g_unbounded"].fillna(False).astype(bool)),
            "wt_burns": _wshare(g, g["roic_spread"] < 0),
            "wt_must_accelerate": _wshare(g, g["hurdle"] > 0),
            "wt_lowconf": _wshare(g, g["fdep"] < FDEP_FLOOR),
            "wt_accrual_pos": _wshare(g, g["accruals"] > 0),
        })
        # The solved block: Exit x, EV/EBITDA, Re-rate, Perp g, Req g, FDep and
        # the coverage they are all subject to. Hurdle stays req_cagr MINUS the
        # sector's own trailing CAGR, so the three cannot contradict each other.
        A = _agg_dcf(g, mkt, (rf_all or {}).get(mkt, 0.0473))
        base = _wmean(g, "hurdle_base")
        out[-1].update({k: v for k, v in A.items() if not k.startswith("_")})
        out[-1]["wt_hurdle"] = (None if A.get("wt_req_cagr") is None or base is None
                                else round(A["wt_req_cagr"] - base, 2))
        # The value-creation spread on the SAME aggregate return the terminal
        # was built from, so the two cannot disagree about the sector.
        out[-1]["wt_roic_cap"] = A.get("_roic_agg")
        out[-1]["wt_roic_spread"] = (
            None if A.get("_roic_agg") is None or A.get("_wacc_agg") is None
            else round(A["_roic_agg"] - A["_wacc_agg"], 2))
    # Size-ordered, so the row that moves the market sits at the top.
    out.sort(key=lambda r: (r["market"], -(r["cap"] or 0), -(r["n"] or 0)))
    return out


# Kept deliberately narrow. The point of the history is to make the IMPLIED
# EXPECTATION columns testable against forward returns; the working-capital and
# credit block moves quarterly and can be re-derived from filings any time, so
# storing it nightly would be paying to duplicate the SEC.
HIST_FIELDS = ["wacc", "fdep", "implied_x", "implied_g", "roic", "roic_spread",
               "req_g0", "req_cagr", "hurdle", "ev_ebitda_now", "x_vs_now", "accruals",
               "sbc_rev", "fcf_sbc_yield", "cod_eff", "cod_spread"]


def append_history(d, as_of):
    """Append tonight's rows to a point-in-time panel.

    THE REASON THIS EXISTS, stated plainly because it pays nothing today: every
    column on this face is a SNAPSHOT. The scanner serves current values only, so
    unlike Highs & Lows nothing here has ever been validated against forward
    returns — the tab's own guide says so, and that is the single biggest thing
    separating it from the parts of this dashboard that carry measured base
    rates. It cannot be fixed retroactively. There is no vendor to buy 2024's
    implied growth from and no way to reconstruct it, because it depends on the
    price and the TTM fundamentals as they stood that night.

    So the fix is to start. ~14 floats x ~3,500 names x 250 sessions is a few MB
    a year in parquet, and in twelve months "does a large negative hurdle predict
    anything at 6 or 12 months" stops being an argument and becomes a query.

    Idempotent: re-running the same session replaces that date's rows rather than
    duplicating them, so a re-run after a failed job is safe.
    """
    # as_of is a settled session (YYYY-MM-DD) since 2026-09-18, not the fetch
    # timestamp it used to be — so this is a plain date now, and tz_convert on a
    # naive stamp would raise. Slicing also makes the "same session replaces its
    # own rows" promise true: two rebuilds on one SGT evening used to normalize
    # to the same UTC day while describing two different closes.
    day = pd.Timestamp(str(as_of)[:10]).normalize()
    cols = [c for c in HIST_FIELDS if c in d.columns]
    snap = d[["symbol"] + cols].copy()
    snap.insert(0, "date", day)
    snap = snap[snap[cols].notna().any(axis=1)]
    for c in cols:
        snap[c] = pd.to_numeric(snap[c], errors="coerce").astype("float32")

    path = config.DATA_DIR / "valuation_history.parquet"
    if path.exists():
        try:
            old = pd.read_parquet(path)
            old = old[old["date"] != day]
            # Schema drift is expected — columns get added and dropped as the tab
            # is corrected. Align rather than let concat build a ragged union, so a
            # field deleted today does not linger as a NaN column forever.
            old = old.reindex(columns=snap.columns)
            snap = pd.concat([old, snap], ignore_index=True)
        except Exception as e:                   # noqa: BLE001
            print(f"  ! history unreadable ({e}) — writing fresh, keeping a .bak")
            path.rename(path.with_suffix(".parquet.bak_unreadable"))
    # Row-count floor (2026-09-01): the concat rewrites the whole store, so a
    # truncated (but readable) old frame would propagate straight back to disk.
    common.guarded_to_parquet(snap, path, index=False, compression="zstd")
    days = snap["date"].nunique()
    print(f"  history: {len(snap):,} rows over {days} session(s) "
          f"→ {path.name} ({path.stat().st_size / 1e6:.2f}MB)")


def _market_frame(mkey, sym_by_tv, sec_by_sym, reg_by_sym, sec, cik_by_sym, rf):
    """One market's whole fetch-and-join, as a single unit of work.

    Split out of main()'s loop for ONE reason: this is the thing that gets a wall
    clock put around it (see MARKET_BUDGET_S). with_deadline needs a callable,
    and a callable that takes everything it reads as an ARGUMENT — rather than
    closing over the loop — is the version that stays correct when a stalled call
    is abandoned and the loop moves on without it.

    Nothing here mutates shared state: `sec`, the three join maps and the CIK map
    are read-only, and the frames are built fresh per call. So an abandoned
    thread computes a DataFrame nobody collects and cannot touch anything that
    ships. Appending to `frames`/`stats` stays in main() for the same reason.

    Returns (raw, d): the scanned frame, and the joined de-duplicated one.
    """
    raw = scan(mkey)
    syms = [sym_by_tv.get(tv) or (norm_us(nm) if mkey == "US" else None)
            for tv, nm in zip(raw["tv"], raw["name"])]
    raw["_sym"] = syms
    raw["_sector"] = [sec_by_sym.get(s) if s else None for s in syms]   # wacc_beta's peer pool
    # SEC frames exist only for US filers; every other market prices its
    # credit and working-capital block off TradingView instead (see derive).
    d = derive(raw, sec if mkey == "US" else {},
               cik_by_sym if mkey == "US" else {}, rf, mkey)
    d["symbol"] = syms
    d["sector"] = [sec_by_sym.get(s) if s else None for s in syms]
    d = d[d["symbol"].notna() & d["sector"].notna()].copy()
    # Keep only rows the universe files under THIS market, so a cross-listed
    # line (NVDA on NEO, an HK H-share) cannot be counted twice.
    d = d[[reg_by_sym.get(s) == markets.MARKETS[mkey]["region"]
           for s in d["symbol"]]]
    d = d[d["sector"] != "ETF"]
    d = d.drop_duplicates(subset="symbol", keep="first")
    return raw, d


def main():
    t0 = time.time()
    rf_all, rf_info = risk_free(detail=True)
    sym_by_tv, sec_by_sym, reg_by_sym = joins()

    # The SEC half is fetched ONCE and used only by the US pass. Periods: the
    # most recent COMPLETE annual pair plus the balance dates that bracket them,
    # so the marginal-cost calculation needs no interpolation.
    yr = datetime.now(timezone.utc).year - 1
    periods = {"d_y0": f"CY{yr}", "d_y1": f"CY{yr - 1}",
               "i_cur": f"CY{yr}Q4I", "i_y1": f"CY{yr - 1}Q4I",
               "i_y2": f"CY{yr - 2}Q4I"}
    # THE SEC HALF IS A BONUS, NOT THE PRODUCT. It supplies SBC and the
    # marginal-vs-legacy cost-of-debt spread for US filers only. When it is
    # unavailable — SEC 403s callers with no contact address in the UA, and has
    # outages — the run must still produce every other column for all eight
    # markets rather than dying. Before this guard a single SEC 403 blanked the
    # entire Capital face, including the seven markets that never touch SEC.
    cik_by_sym, sec = {}, {}
    try:
        print(f"  SEC frames: {periods}")
        cik_by_sym = cik_by_ticker()
        sec = sec_block(periods)
    except Exception as e:                           # noqa: BLE001
        hint = ("" if SEC_CONTACT else
                "  set SEC_CONTACT=<your email> — SEC now rejects a UA without one.")
        print(f"  ! SEC unavailable ({type(e).__name__}: {e}) — US falls back to "
              f"TradingView's effective rate; SBC and marginal cost of debt "
              f"will be blank.{hint}")

    frames, stats = [], {}
    mkts = list(markets.MARKETS)
    _last_scan_t = 0.0            # see the throttle-spacing note below
    for i, mkey in enumerate(mkts):
        print(f"  {mkey}…", end=" ", flush=True)
        # TWO CLOCKS, both wall clocks. The stage budget is what stops 20
        # individually-bounded markets from adding up to an unbounded night; the
        # per-market budget is what stops any ONE of them spending the whole
        # stage. A market that blows either is skipped down the same path a
        # market that fails outright already takes, so the run continues.
        left = STAGE_BUDGET_S - (time.time() - t0)
        if left <= 0:
            print(f"SKIPPED (stage budget {STAGE_BUDGET_S:.0f}s spent) "
                  f"— market skipped")
            stats[mkey] = 0
            continue
        try:
            _last_scan_t = time.time()   # spacing is measured call-to-call
            # Arguments bound HERE, on this thread, rather than read from the
            # loop inside the callable: an abandoned call keeps running while the
            # loop moves on, and a late-bound `mkey` would have it finish some
            # other market's work.
            raw, d = common.with_deadline(
                lambda k=mkey, rf=rf_all[mkey]: _market_frame(
                    k, sym_by_tv, sec_by_sym, reg_by_sym, sec, cik_by_sym, rf),
                min(MARKET_BUDGET_S, left), label=f"market {mkey}")
        except Exception as e:                       # noqa: BLE001
            print(f"FAILED ({type(e).__name__}: {e}) — market skipped")
            stats[mkey] = 0
            continue
        stats[mkey] = len(d)
        cl = CAP_LAG.get(mkey) or {}
        print(f"{len(raw)} scanned -> {len(d)} joined · cap struck "
              f"close[{cl.get('usual_k', 0)}] usually, {cl.get('rescaled', 0)} "
              f"rescaled (median {cl.get('median_adj_pct', 0)}%)")
        frames.append(d)
        # THROTTLE SPACING, NOT A FIXED PAUSE (2026-09-08). This used to be an
        # unconditional `time.sleep(8)` after every market, and profiling put
        # 168s of fetch_valuation's 443s — 38% of the stage — inside time.sleep
        # across 21 calls. The guard it implements is a spacing rule between
        # SCANNER CALLS, but the per-market work between two calls already
        # averages ~12.5s, so the run was waiting a further 8s on top of a gap
        # it had already earned. Sleeping only the REMAINDER preserves the
        # >=8s spacing exactly (it can never sleep less than the rule needs)
        # while charging nothing when the compute already covered it.
        if i < len(mkts) - 1:
            _gap = THROTTLE_GAP_S - (time.time() - _last_scan_t)
            if _gap > 0:
                time.sleep(_gap)

    if not frames:
        raise SystemExit("every market failed — refusing to write")
    d = pd.concat(frames, ignore_index=True)
    # THE CYCLICALITY FLAG. For the top third of the tape by its own
    # revenue-growth volatility, no trailing window predicts the next five years
    # at all (Spearman 0.014-0.083 against 0.39-0.47 for the steady third — see
    # _rev_history), so Hurdle is marked there rather than quietly trusted. The
    # cut is pooled across markets on purpose: it is a property of the BUSINESS,
    # not of the market it lists in.
    if "rev_vol" in d.columns and d["rev_vol"].notna().sum() > 50:
        cut = d["rev_vol"].quantile(2 / 3)
        d["rev_vol_hi"] = (d["rev_vol"] >= cut).where(d["rev_vol"].notna())
    else:
        d["rev_vol_hi"] = np.nan
    rf = rf_all["US"]                    # envelope default; per row it is gbar/wacc
    print(f"  {len(d)} joined to the rotation universe across "
          f"{sum(1 for v in stats.values() if v)} markets")

    # A+H CLASS PIECES NEED THEIR OWN LEVELS (2026-09-17). A split line missing a
    # company-level input takes its twin's, converted between the two listing
    # currencies (dup_lines.json from this run's fetch_fundamentals). The per-row
    # SOLVES (wacc, implied x/g, req g, hurdle, fdep, verdict) are not re-run, so
    # they stay blank on a filled line; the sector aggregate re-solves on the sums.
    _dups, _split = share_classes.load_lines()
    d, _fills = share_classes.fill_from_twin(
        d, _local_per_usd, _split, lvl_local=True, lvl_cols=TWIN_LVL_COLS,
        ev_cols=(("ev", "mcap", 1.0, False), ("dcf_ev", "mcap", 1e-6, True)),
        rate_cols=TWIN_RATE_COLS)
    print("  twin fills: " + (", ".join(f"{k} {v}" for k, v in sorted(_fills.items()))
                              or "none needed"))

    d = mask_by_sector(d)
    d = pct_ranks(d)
    d["vdict"], d["credit_flag"] = verdict(d)

    # ROUND-TRIP CHECK. The forward and reverse runs share _fade_path, so feeding
    # the solved growth back through the forward model MUST return the price it
    # was solved from. This is the one assertion that catches a refactor breaking
    # the pair apart, and it is cheap. Tolerance is 0.5% of EV; anything worse
    # means the bisection did not converge or the two directions have drifted.
    thin = d["g0_thin"].fillna(False).astype(bool)
    chk = d[d["req_g0"].notna() & ~thin]
    if len(chk):
        w, gt = chk["wacc"], terminal_g(chk["wacc"], chk["gbar"])
        yrs = pd.Series(float(PROJ_YEARS), index=chk.index)
        back = forward_ev(chk, chk["req_g0"] / 100, w, gt, yrs,
                          terminal_roic(chk["roic"] / 100, w))
        err = ((back - chk["ev"]) / chk["ev"]).abs()
        bad = int((err > 0.005).sum())
        print(f"  round-trip: {len(chk)} rows, median error {err.median():.2e}, "
              f"{bad} over 0.5%")
        if bad > 0.01 * len(chk):
            raise SystemExit("ABORT: forward and reverse runs disagree — "
                             "the solve is not inverting the model it claims to.")

    rows = {}
    fields = [f for f in ROW_FIELDS if f in d.columns] + \
             [f + "_p" for f in PCT_FIELDS if f + "_p" in d.columns]
    int_f = {f + "_p" for f in PCT_FIELDS}
    # SIX DECIMALS ON THE RATES, three everywhere else. These are FRACTIONS, so
    # three decimals is 0.1pp of resolution — and the Expectations panel re-runs
    # the model on them client-side, where 0.05pp of WACC is worth ~1% of
    # enterprise value. Shipped at three, the panel's own round-trip assertion
    # (feed Req g back, must return today's EV) read -0.67% on META, which is the
    # rounding and nothing else. The assertion is only useful if it is not
    # drowned by the payload's own precision.
    hi_prec = {"wacc", "coe", "wacc_alt", "fdep", "implied_g", "roic_t", "roic",
               "beta5", "beta1"}
    for rec in d[["symbol"] + fields].to_dict("records"):
        sym = rec.pop("symbol")
        clean = {}
        for k, v in rec.items():
            if v is None or (isinstance(v, float) and not np.isfinite(v)):
                continue
            if isinstance(v, (bool, np.bool_)):
                if v:
                    clean[k] = True
            elif isinstance(v, str):
                clean[k] = v
            elif isinstance(v, (np.floating, float, np.integer, int)):
                clean[k] = (int(round(float(v))) if k in int_f
                            else round(float(v), 6 if k in hi_prec else 3))
        if clean:
            rows[sym] = clean

    # SECTOR AGGREGATES COUNT EACH COMPANY ONCE (this face had no cross-listing
    # de-dupe before 2026-09-17) and A+H lines at their class values, off the
    # dup_lines.json fetch_fundamentals wrote earlier in this run (loaded above).
    # Rows above stay per line.
    agg = share_classes.weighted_view(d, _dups, _split, cap_cols=AGG_CAP_COLS,
                                      lvl_cols=AGG_LVL_COLS, ev_cols=("ev",),
                                      ev_cap_col="mcap")
    print(f"  sector aggregates: {len(d) - len(agg)} duplicate lines excluded, "
          f"{int(d['symbol'].isin(set(_split)).sum())} A+H lines at class values")

    env = {
        # SETTLED SESSION, not the fetch wall clock (fixed 2026-09-18). This
        # stamp is what the platform ages every other file against, so a
        # rebuild outside the nightly window used to date it a day AHEAD of
        # the close it describes and read 19 current files as stale. The
        # wall clock is kept as `fetched_at` — it was never the session.
        "as_of": common.settled_session(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "region": "All markets",
        "markets": {m: stats.get(m, 0) for m in mkts},
        # Per-market model constants, shipped so the tab can state its own
        # assumptions per row rather than quoting a US number at a Japanese one.
        "constants": {m: {"rf": round(rf_all[m], 5),
                          "erp": markets.erp(m),
                          "tax": markets.tax(m),
                          "terminal_bar": round(markets.terminal_bar(rf_all[m]), 5),
                          # rf_basis always; rf_raw / rf_held_date / rf_suspect
                          # when the 10Y was a vendor bad print (TW 2026-09-24)
                          # — the Capital face marks Rf and Term bar from them.
                          **markets.rf_meta(rf_info.get(m))}
                      for m in mkts},
        "rf": rf, "erp": ERP, "proj_years_min": PROJ_YEARS, "proj_years_max": MAX_PROJ_YEARS,
        "terminal_bar": TERMINAL_G_BAR, "fdep_floor": FDEP_FLOOR,
        "n": len(rows),
        "sectors": sector_rows(agg, rf_all),
        "rows": rows,
    }
    if OUT.exists():
        try:
            prev = int(json.loads(OUT.read_text()).get("n", 0))
        except Exception:                        # noqa: BLE001
            prev = 0
        if prev and len(rows) < prev * 0.5:
            raise SystemExit(f"ABORT: {len(rows)} names vs {prev} on disk — "
                             "refusing to overwrite good data with a degraded run.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(env, separators=(",", ":")))
    try:
        append_history(d, env["as_of"])
    except Exception as e:                       # noqa: BLE001
        # Never let the panel cost the tab. History is a bonus; valuation.json
        # is the product.
        print(f"  ! history append failed ({type(e).__name__}: {e})")
    cov = lambda f: 100 * sum(1 for r in rows.values() if f in r) / max(1, len(rows))  # noqa: E731
    print(f"  wrote {OUT.name} — {len(rows)} names, "
          f"{OUT.stat().st_size / 1e6:.2f}MB in {time.time() - t0:.1f}s")
    print(f"  coverage: accruals {cov('accruals'):.0f}% · implied x {cov('implied_x'):.0f}% "
          f"· cost of debt {cov('cod_eff'):.0f}% · marginal {cov('cod_marg'):.0f}% "
          f"· DSO {cov('dso'):.0f}% · DIO {cov('dio'):.0f}% · SBC {cov('sbc_rev'):.0f}%"
          f"  required g0 {cov('req_g0'):.0f}% · hurdle {cov('hurdle'):.0f}%")


if __name__ == "__main__":
    main()
