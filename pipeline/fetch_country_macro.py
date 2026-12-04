"""fetch_country_macro.py — per-COUNTRY macro context for the 🌐 Countries board.

WHY THIS FILE EXISTS. The country comparison board aggregates COMPANY data —
medians and breadth over each market's listed tape. That answers "are these
companies cheap / growing / earning their cost of capital" but it cannot answer
the question sitting underneath it: what economy are they listed in. A market
whose typical company grows revenue 11% is telling you something different when
inflation is 4.5% (India) than when it is 0.4% (Switzerland), and a 6.9%
sovereign yield is why India's required-return columns look the way they do.

So this writes one row per market with the macro frame: output and its growth,
the price level, the policy rate, the three debt stocks, and the whole sovereign
curve rather than just the 10-year the WACC already uses.

v2 (2026-09-03) — CHANGES, NOT ONLY LEVELS. A level says where a country is; the
Macro tab is built to answer which way it is moving. Every series now ships
`<key>_asof`, `<key>_chg` {horizon: value} and `<key>_chg_basis` {horizon: date}
computed off data/macro_history.parquet (see macro_history.py, which owns the
store, the seed and the nightly append), plus a `series_meta` block describing
each column and a `verdicts` block ranking the markets whose borrowing cost,
inflation, debt and growth are moving most. The horizon ladder is the FX board's
(1D…60M). Sovereign tenors are daily series, so their change is a bar-count
difference in basis points; every ECONOMICS series is periodic (nothing on that
feed is daily — the probe checked), so 12M…60M compare with the newest print at
least N years older and 1D…6M carry "vs prior print" instead of pretending a
monthly CPI has a one-day change.

SERIES SELECTION IS DELIBERATE, AND SEVERAL ARE TRAPS.
  * ECONOMICS:xxGDPD is the **GDP DEFLATOR**, not government debt to GDP. It is
    a plausible-looking 100-170 for every country and shipping it as a debt
    ratio would have been badly and invisibly wrong (Japan would have read
    116% against its real 249%). The correct series is xxGDG.
  * TVC:xx03M returns a DISCOUNT PRICE, not a yield — India 98.74, Japan 99.75.
    The short end therefore starts at 1Y, which is a real yield everywhere.
  * ECONOMICS:xxBCOI is the ISM PMI in the US and something else everywhere
    else: ifo in Germany, the Tankan DI in Japan, a net balance in the UK
    (-36 while the real UK manufacturing PMI was 51.7). It is shipped as a
    z-score against its own history and labelled business confidence, never PMI.
  * ECONOMICS:xxCCI has the same mixed-scale problem (US 51.7, KR 104.5,
    DE -26.6) and is likewise shipped as a z-score.
  * ECONOMICS:xxM2 and xxFER and xxTOT are absolutes on national bases: the
    LEVEL is not comparable across markets, the change is. They ship as
    growth / percent change only.
Every band-checked ratio is dropped rather than shipped when it falls outside a
sanity range: these are the columns most likely to be silently repointed by the
vendor, and a wrong debt ratio is worse than a blank one. Availability, cadence
and the verification checks behind `verified` come from MACRO_SERIES_PROBE.md.

UNITS. GDP and GDP per capita come back in USD already. Government debt to GDP
and household debt to GDP are percentages. External debt is an absolute in the
country's OWN currency (Japan's is 761 TRILLION, i.e. yen), so it is converted
at the live cross before being expressed against GDP — otherwise Japan would
read 17,000% of GDP.

Output: web/data/country_macro.json
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import gdp as gdp_wb
import macro_history as mh
import yield_guard as yg
import markets as mkts
import tv_source

OUT = config.WEB_DATA_DIR / "country_macro.json"

# market -> (ISO2 for the ECONOMICS/TVC feeds, currency external debt is quoted in).
# The currency is the market's own, EXCEPT the UK: LSE equities quote in pence
# (GBX) but the economics series are in real pounds, so this map must say GBP.
ISO = {
    "US":        ("US", "USD"),
    "India":     ("IN", "INR"),
    "Japan":     ("JP", "JPY"),
    "Korea":     ("KR", "KRW"),
    "Hong Kong": ("HK", "HKD"),
    "Taiwan":    ("TW", "TWD"),
    "Canada":    ("CA", "CAD"),
    "Singapore": ("SG", "SGD"),
    "UK":        ("GB", "GBP"),
    "Germany":   ("DE", "EUR"),
    "France":    ("FR", "EUR"),
    "Switzerland": ("CH", "CHF"),
    "Netherlands": ("NL", "EUR"),
    "Italy":       ("IT", "EUR"),
    "Spain":       ("ES", "EUR"),
    "Sweden":      ("SE", "SEK"),
    "Denmark":     ("DK", "DKK"),
    "Norway":      ("NO", "NOK"),
    "Poland":      ("PL", "PLN"),
    "Finland":     ("FI", "EUR"),
    "Australia":   ("AU", "AUD"),
    "China":       ("CN", "CNY"),
}

# 03M is a price, not a yield. 03Y and 20Y added 2026-09-03. Only 05Y and 10Y
# are served for all 20 markets; the counts are the probe's tenor matrix and ride
# along into series_meta so the UI knows a blank cell is an absent symbol rather
# than a failed fetch.
TENORS = ["01Y", "02Y", "03Y", "05Y", "10Y", "20Y", "30Y"]
# Markets whose ECONOMICS:{ISO}BOT is already in USD (their official trade
# statistics are dollar-denominated) — verified against the scanner 2026-09-25.
BOT_USD_ISO = {"IN", "KR", "TW", "CN"}
# Australia (2026-09-07) is the FIRST market on this tape to serve every tenor
# 1Y-30Y, so it adds one to all seven counts.
TENOR_MARKETS = {"01Y": 16, "02Y": 20, "03Y": 18, "05Y": 21,
                 "10Y": 21, "20Y": 18, "30Y": 17}

# ---------------------------------------------------------------------------
# THE SERIES TABLE. One row per shipped column: where it comes from, what it
# means, how a change in it should be read, and what makes it implausible.
#   suffix   ECONOMICS:<ISO><suffix>
#   unit     level unit; chg  how a change is computed ("diff" | "pct")
#   cadence  print frequency (from the probe — nothing here is daily)
#   family   spec §2 band: growth | prices | labour | external | fiscal |
#            credit | sentiment | curve
#   good     which direction is the good news, for the UI's heat ("down" for
#            yields / inflation / unemployment / debt, "up" for growth and
#            confidence, "neutral" when it is genuinely ambiguous)
#   band     sanity range; a value outside it is dropped, never shipped
#   n_mkt    markets the probe resolved it for (2026-09-03; Australia
#            re-probed 2026-09-07 and serves 26 of the 28 — every series
#            here except EDTGDP, the vendor ratio only six markets get,
#            and M2 — so all but those two counts gained one)
#   verified published-figure check, or None where nobody has checked yet
# ---------------------------------------------------------------------------
S = dict          # readability
SERIES = {
    # ---- growth ----------------------------------------------------------
    "gdp_usd": S(suffix="GDP", label="GDP", unit="USD", chg="pct", cadence="annual",
                 family="growth", good="up", band=None, n_mkt=21, verified=None,
                 note="Nominal GDP in USD — comparable as published."),
    "gdp_yy": S(suffix="GDPYY", label="Real GDP YoY", unit="%", chg="diff",
                cadence="quarterly", family="growth", good="up", band=(-15, 20),
                n_mkt=21, verified=None),
    "gdp_qq": S(suffix="GDPQQ", label="GDP QoQ", unit="%", chg="diff",
                cadence="quarterly", family="growth", good="up", band=(-15, 20),
                n_mkt=21, verified=None,
                note="Labelled 'Real GDP QoQ' in the US/JP/DE and 'GDP Growth Rate' "
                     "elsewhere — the same quarter-on-quarter concept."),
    "gdp_pc": S(suffix="GDPPC", label="GDP per capita", unit="USD", chg="pct",
                cadence="annual", family="growth", good="up", band=None,
                n_mkt=20, verified=None),
    "ip_yy": S(suffix="IPYY", label="Industrial production YoY", unit="%", chg="diff",
               cadence="monthly", family="growth", good="up", band=(-40, 60),
               n_mkt=21, verified=None),
    "retail_yy": S(suffix="RSYY", label="Retail sales YoY", unit="%", chg="diff",
                   cadence="monthly", family="growth", good="up", band=(-40, 60),
                   n_mkt=20, verified=None, note="Not served for India."),
    # ---- prices ----------------------------------------------------------
    "cpi_yy": S(suffix="IRYY", label="CPI YoY", unit="%", chg="diff",
                cadence="monthly", family="prices", good="down", band=(-5, 60),
                n_mkt=21, verified="IN 4.45 matches MoSPI Jul-2026 provisional"),
    "core_cpi_yy": S(suffix="CIR", label="Core CPI YoY", unit="%", chg="diff",
                     cadence="monthly", family="prices", good="down", band=(-5, 40),
                     n_mkt=19, verified=None, note="Not served for India or Hong Kong."),
    "ppi_yy": S(suffix="PPIYY", label="Producer prices YoY", unit="%", chg="diff",
                cadence="monthly", family="prices", good="down", band=(-30, 80),
                n_mkt=21, verified=None),
    "policy": S(suffix="INTR", label="Policy rate", unit="%", chg="diff",
                cadence="monthly", family="prices", good="down", band=(-2, 60),
                n_mkt=21, verified="KR 3.00 matches the BoK's Aug-2026 decision"),
    # ---- labour ----------------------------------------------------------
    "unemp": S(suffix="UR", label="Unemployment", unit="%", chg="diff",
               cadence="monthly", family="labour", good="down", band=(0, 40),
               n_mkt=21, verified="US 4.1 matches BLS Jul-2026"),
    "youth_unemp": S(suffix="YUR", label="Youth unemployment", unit="%", chg="diff",
                     cadence="monthly", family="labour", good="down", band=(0, 70),
                     n_mkt=20, verified=None, note="Not served for Singapore; India's "
                                                   "print series stops in 2021."),
    "wage_yy": S(suffix="WG", label="Wage growth YoY", unit="%", chg="diff",
                 cadence="monthly", family="labour", good="neutral", band=(-20, 40),
                 n_mkt=15, verified=None,
                 note="14 markets: absent for IN, KR, HK, TW, SG, DK."),
    # ---- external --------------------------------------------------------
    "ca_gdp": S(suffix="CAG", label="Current account / GDP", unit="%", chg="diff",
                cadence="annual", family="external", good="up", band=(-30, 40),
                n_mkt=21, verified="DE 4.5 vs Eurostat 4.4 (Dec-2025) — vintage/rounding"),
    "tot": S(suffix="TOT", label="Terms of trade", unit="index", chg="pct",
             cadence="mixed", family="external", good="neutral", band=None,
             n_mkt=21, display="chg", verified=None,
             note="Index on a national base year — levels are not comparable across "
                  "markets, so only the percent change is shipped as a column."),
    "fx_reserves": S(suffix="FER", label="FX reserves", unit="USD", chg="pct",
                     cadence="monthly", family="external", good="neutral", band=None,
                     n_mkt=21, display="chg", verified=None,
                     note="Absolute reserves on national reporting bases; shipped as "
                          "percent change only."),
    "ext_debt_gdp_tv": S(suffix="EDTGDP", label="External debt / GDP (vendor)",
                         unit="%", chg="diff", cadence="quarterly", family="external",
                         good="down", band=(0, 800), n_mkt=6, verified=None,
                         note="The vendor's clean ratio — no currency guessing — but "
                              "only six markets. Kept as a cross-check on ext_debt_gdp, "
                              "which is derived from the absolute series."),
    # ---- fiscal ----------------------------------------------------------
    "govt_debt_gdp": S(suffix="GDG", label="Govt debt / GDP", unit="%", chg="diff",
                       cadence="annual", family="fiscal", good="down", band=(0, 400),
                       n_mkt=21, verified="JP 248.7 matches the published figure"),
    "budget_gdp": S(suffix="GBP", label="Budget balance / GDP", unit="%", chg="diff",
                    cadence="annual", family="fiscal", good="up", band=(-25, 15),
                    n_mkt=21, verified="US -5.9 matches the CBO's FY2025 deficit"),
    "govt_spend_gdp": S(suffix="GSG", label="Govt spending / GDP", unit="%", chg="diff",
                        cadence="annual", family="fiscal", good="neutral", band=(5, 70),
                        n_mkt=17, verified=None,
                        note="Not served for HK, TW, CA, SG."),
    # ---- money & credit --------------------------------------------------
    "hh_debt_gdp": S(suffix="HDG", label="Household debt / GDP", unit="%", chg="diff",
                     cadence="quarterly", family="credit", good="down", band=(0, 250),
                     n_mkt=20, verified=None),
    "private_debt_gdp": S(suffix="PDG", label="Private debt / GDP", unit="%", chg="diff",
                          cadence="annual", family="credit", good="down", band=(0, 400),
                          n_mkt=17, verified=None,
                          note="Annual and lagged ~18 months; absent for IN, HK, TW, SG."),
    "lending_rate": S(suffix="BLR", label="Bank lending rate", unit="%", chg="diff",
                      cadence="monthly", family="credit", good="down", band=(0, 60),
                      n_mkt=17, verified=None, note="Absent for CH, SE, NO, PL."),
    # ---- sentiment -------------------------------------------------------
    "cons_conf": S(suffix="CCI", label="Consumer confidence (z)", unit="z", chg="diff",
                   cadence="monthly", family="sentiment", good="up", band=(-6, 6),
                   n_mkt=19, derived_from_history=True, verified=None,
                   note="National surveys on incompatible scales (US 51.7, KR 104.5, "
                        "DE -26.6), so the column is a z-score against the series' own "
                        "5-year history, not the raw index."),
    "bus_conf": S(suffix="BCOI", label="Business confidence (z)", unit="z", chg="diff",
                  cadence="monthly", family="sentiment", good="up", band=(-6, 6),
                  n_mkt=20, derived_from_history=True, ver_ok=False,
                  verified="FAILED as a PMI: GB -36 vs the real UK Aug-2026 "
                           "manufacturing PMI 51.7 — a different survey",
                  note="THIS IS NOT A PMI outside the US. US = ISM (54.6), Japan = "
                       "Tankan DI, Germany = ifo, UK = a net balance. Shipped as a "
                       "z-score against its own history and never labelled PMI."),
    "m2_yy": S(suffix="M2", label="M2 growth YoY", unit="%", chg="diff",
               cadence="monthly", family="credit", good="neutral", band=(-30, 80),
               n_mkt=20, derived_from_history=True, verified=None,
               note="The M2 level is a national absolute; the column is its "
                    "year-on-year growth, computed from the history store. Not "
                    "served for Australia."),
    # ---- internal (consumed, not shipped as-is) --------------------------
    "_ext_debt_lcl": S(suffix="ED", internal=True, cadence="quarterly"),
    "_bot_lcl": S(suffix="BOT", internal=True, cadence="monthly"),
}

# suffix -> output key. Kept under its original name because macro_history's
# symbol list and any external caller still read it.
ECON = {spec["suffix"]: key for key, spec in SERIES.items()}

# 2026-10-19: the euro members' own ECONOMICS:<ISO>INTR series stopped on 2025-09-11 (the Countries board
# carried a 13-month-old policy rate). Their policy rate IS the ECB's, so the INTR suffix reads
# ECONOMICS:EUINTR for them. Only the policy series is re-routed; CPI, GDP etc. stay national.
EURO_POLICY_ISO = {"DE": "EU", "FR": "EU", "NL": "EU", "IT": "EU", "ES": "EU", "FI": "EU"}


def econ_sym(iso, suffix):
    """ECONOMICS:<ISO><suffix>, with the euro-area policy rate routed to the ECB series."""
    if suffix == "INTR":
        iso = EURO_POLICY_ISO.get(iso, iso)
    return f"ECONOMICS:{iso}{suffix}"

# Sanity bands, derived from the table (same shape as v1 for compatibility).
BANDS = {k: v["band"] for k, v in SERIES.items() if v.get("band")}

# Columns computed here rather than fetched: the curve, its slopes, the real
# yield and real policy rate, and the two absolutes converted to USD.
DERIVED = {
    "gdp_usd_tn": S(label="GDP", unit="USD tn", chg="pct", cadence="annual",
                    family="growth", good="up", source="ECONOMICS:{ISO}GDP"),
    "ext_debt_gdp": S(label="External debt / GDP", unit="%", chg="diff",
                      cadence="quarterly", family="external", good="down",
                      source="ECONOMICS:{ISO}ED ÷ GDP",
                      note="The absolute external-debt series divided by nominal GDP. "
                           "The vendor's currency for the absolute is INCONSISTENT by "
                           "country, so the basis is resolved per market and recorded "
                           "in ext_debt_basis; the same basis is applied to the whole "
                           "history, and GDP is carried forward from its annual print."),
    "bot_usd_bn": S(label="Trade balance", unit="USD bn", chg="diff", cadence="monthly",
                    family="external", good="up", source="ECONOMICS:{ISO}BOT",
                    note="Converted at the live cross, history included — so the change "
                         "is in today's dollars, not each month's."),
    "real_policy": S(label="Real policy rate", unit="%", chg="diff", cadence="monthly",
                     family="prices", good="neutral",
                     source="ECONOMICS:{ISO}INTR − ECONOMICS:{ISO}IRYY",
                     note="Policy rate minus CPI, both monthly prints."),
    "slope_10_2": S(label="10Y − 2Y", unit="%", chg="diff_bp", cadence="daily",
                    family="curve", good="neutral", source="TVC:{ISO}10Y − TVC:{ISO}02Y"),
    "slope_30_10": S(label="30Y − 10Y", unit="%", chg="diff_bp", cadence="daily",
                     family="curve", good="neutral",
                     source="TVC:{ISO}30Y − TVC:{ISO}10Y"),
    "real_10y": S(label="Real 10Y", unit="%", chg="diff_bp", cadence="daily",
                  family="curve", good="down", source="TVC:{ISO}10Y − CPI",
                  note="The 10-year less the latest CPI print carried forward onto "
                       "every trading day — the number that compares across borders, "
                       "since a 6.9% Indian nominal yield beside 4.5% inflation is not "
                       "a high rate."),
}

HORIZONS = list(mh.BOARD_HORIZONS)
# Which chips mean anything for a given cadence (the UI greys the rest). A
# monthly series has no 1D change; an annual one has nothing below 12M except
# "vs prior print", which the short chips carry.
CADENCE_HORIZONS = {
    "daily": HORIZONS,
    "weekly": ["1W", "1M", "3M", "6M", "12M", "24M", "36M", "48M", "60M"],
    "monthly": ["1M", "3M", "6M", "12M", "24M", "36M", "48M", "60M"],
    "quarterly": ["3M", "6M", "12M", "24M", "36M", "48M", "60M"],
    "mixed": ["3M", "6M", "12M", "24M", "36M", "48M", "60M"],
    "annual": ["12M", "24M", "36M", "48M", "60M"],
}
Z_WINDOW_YEARS = 5
MIN_VERDICT_MARKETS = 8


def fx_per_usd(ccys):
    """Units of each currency per 1 USD, live."""
    want = sorted({c for c in ccys if c != "USD"})
    got = tv_source.scan([f"FX_IDC:USD{c}" for c in want], columns=["close"])
    out = {"USD": 1.0}
    for c in want:
        v = (got.get(f"FX_IDC:USD{c}") or {}).get("close")
        if v and v > 0:
            out[c] = float(v)
    return out


def _scan_batched(syms, columns, batch=180, pause=1.2):
    out = {}
    for k in range(0, len(syms), batch):
        out.update(tv_source.scan(syms[k:k + batch], columns=columns))
        if k + batch < len(syms):
            time.sleep(pause)
    return out


def _asof(rec, series):
    """As-of date for a LEVEL — the later of the scanner's last-observation stamp
    and the newest bar in the history store. They disagree in both directions:
    the scanner stamps TVC yields with the prior session, while between nightly
    appends it is the scanner that carries a new monthly print first."""
    cands = []
    t = (rec or {}).get("time")
    if t:
        try:
            cands.append(datetime.fromtimestamp(int(t), timezone.utc).date().isoformat())
        except Exception:
            pass
    if series is not None and len(series):
        cands.append(series.index[-1].date().isoformat())
    return max(cands) if cands else None


def _with_live_print(series, value, rec, spec):
    """The stored history with the scanner's live print as its newest point (v5, 2026-10-25).

    Every row's LEVEL is the scanner's live print, but its change block was computed on
    data/macro_history.parquet alone, and for the ECONOMICS series the chart-websocket
    history runs one or two prints behind the scanner: on 2026-10-25 the store's newest UK
    CPI was July (2.9) while the level shipped was September's (3.5), so Δ12M read -0.9pp
    (Jul 2025 → Jul 2026) beside a number whose true year-on-year move was -0.3pp (Sep → Sep),
    and every 'heating / cooling' verdict and chart tail inherited the lag (CPI 22 of 22
    markets, policy 21, unemployment 19). Appending the live print at its own period makes
    the level and the end of its change the same print. A print for the period the store
    already ends on replaces that bar (a revision); a scanner stamp older than the store is
    ignored. Daily series are untouched — the nightly append keeps them current and the
    scanner stamps TVC yields with the prior session. In memory only: the store is not
    written here."""
    if series is None or value is None or spec.get("cadence") == "daily":
        return series
    t = (rec or {}).get("time")
    if not t:
        return series
    try:
        d = pd.Timestamp(datetime.fromtimestamp(int(t), timezone.utc).date())
        v = float(value)
    except Exception:
        return series
    if v != v or v in (float("inf"), float("-inf")):
        return series
    s = series.copy()
    if len(s):
        last = s.index[-1]
        if d < last - pd.Timedelta(days=5):
            return series                     # the scanner is behind the store: keep the store
        if abs((d - last).days) <= 5:
            if float(s.iloc[-1]) == v:
                return series
            s.iloc[-1] = v                    # the same period, revised
            return s
    s.loc[d] = v
    return s.sort_index()


def _pct_change(s, horizon, periodic, nd=2):
    """Percent change, for series whose LEVEL is a national absolute or index."""
    if s is None or len(s) < 2:
        return None, None
    if periodic:
        if horizon in mh.PRIOR_PRINT_HORIZONS:
            base_i = -2
        else:
            months = mh.CALENDAR_MONTHS.get(horizon)
            if months is None:
                return None, None
            prior = s[s.index <= s.index[-1] - pd.DateOffset(months=months)]
            if prior.empty or (s.index[-1] - pd.DateOffset(months=months)
                               - prior.index[-1]).days > mh.BASIS_TOLERANCE_DAYS:
                return None, None
            base_i = s.index.get_loc(prior.index[-1])
    else:
        n = mh.BOARD_HORIZONS.get(horizon)
        if n is None or len(s) <= n:
            return None, None
        base_i = -1 - n
    base = float(s.iloc[base_i])
    if base == 0:
        return None, None
    return (common.rnd((float(s.iloc[-1]) / base - 1) * 100, nd),
            s.index[base_i].date().isoformat())


def change_block(s, spec, scale=1.0):
    """(chg {H: value}, basis {H: date}, chg_kind) for one series."""
    cadence = spec.get("cadence", "monthly")
    periodic = cadence != "daily"
    mode = spec.get("chg", "diff")
    chg, basis = {}, {}
    for h in HORIZONS:
        if mode == "pct":
            v, b = _pct_change(s, h, periodic)
        elif periodic:
            v, b = mh.periodic_change(s, h)
            v = common.rnd(v * scale, 2) if v is not None and scale != 1.0 else v
        else:
            v, b = mh.daily_change(s, h, scale=100.0 if mode == "diff_bp" else 1.0,
                                   nd=1 if mode == "diff_bp" else 2)
        chg[h], basis[h] = v, b
    kind = "prior_print" if periodic else "calendar"
    return chg, basis, kind


def chg_unit(spec):
    """What a change in this column is measured in — a yield moves in basis
    points, a percentage moves in percentage points, an absolute in percent."""
    mode = spec.get("chg", "diff")
    if mode == "pct":
        return "%"
    if mode == "diff_bp":
        return "bp"
    u = spec.get("unit")
    return {"%": "pp", "z": "z"}.get(u, u)


def _yoy_series(s):
    """Year-on-year % growth of a level series, on the series' own cadence."""
    if s is None or len(s) < 14:
        return None
    gap = pd.Series(s.index).diff().dt.days.median()
    if not gap or gap <= 0:
        return None
    per_year = max(1, int(round(365.0 / gap)))
    if len(s) <= per_year:
        return None
    return (s / s.shift(per_year) - 1.0).dropna() * 100.0


def _z_series(s):
    """z-score of a print series against its own trailing 5 years — the only way
    to put surveys with incompatible scales (ISM 54.6, ifo 88.8, a UK net
    balance of -36) on one axis."""
    if s is None or len(s) < 24:
        return None
    gap = pd.Series(s.index).diff().dt.days.median()
    per_year = max(1, int(round(365.0 / (gap or 30))))
    win = max(24, per_year * Z_WINDOW_YEARS)
    m = s.rolling(win, min_periods=24).mean()
    sd = s.rolling(win, min_periods=24).std()
    z = ((s - m) / sd).replace([float("inf"), float("-inf")], None).dropna()
    return z if len(z) else None


def build():
    names = [m for m in mkts.MARKETS if m in ISO]
    econ_syms, curve_syms = [], []
    for m in names:
        iso = ISO[m][0]
        econ_syms += [econ_sym(iso, s) for s in ECON]      # euro policy → EUINTR (2026-10-19)
        curve_syms += [f"TVC:{iso}{t}" for t in TENORS]

    print(f"  scanning {len(econ_syms)} economics + {len(curve_syms)} curve symbols…")
    econ = _scan_batched(econ_syms, columns=["close", "time"])
    time.sleep(1.5)
    curve = _scan_batched(curve_syms, columns=["close", "time"])
    fx = fx_per_usd([ISO[m][1] for m in names])

    store = mh.load_store()
    print(f"  history store: {len(store)} symbols"
          if store else "  ! history store missing — Δ columns will be null")

    rows, dropped, meta = {}, [], {}
    for m in names:
        iso, ccy = ISO[m]
        rate = fx.get(ccy)
        r = {"market": m, "iso": iso, "ccy": ccy}
        chg_all, basis_all, kind_all, asof_all = {}, {}, {}, {}

        def ship(key, spec, level, series, rec=None, scale=1.0, source=None):
            """Write a level, its as-of and its whole change block, and register
            the column in series_meta the first time it is seen."""
            r[key] = level
            asof_all[key] = _asof(rec, series)
            c, b, kind = change_block(series, spec, scale=scale)
            chg_all[key], basis_all[key], kind_all[key] = c, b, kind
            if key not in meta:
                cad = spec.get("cadence")
                meta[key] = {
                    "label": spec.get("label", key), "unit": spec.get("unit"),
                    "chg_unit": chg_unit(spec), "cadence": cad,
                    "source": source or spec.get("source", ""),
                    "family": spec.get("family"), "good_direction": spec.get("good"),
                    "verified": bool(spec.get("ver_ok", spec.get("verified"))),
                    "chg_kind": kind,
                    "prior_print_horizons": ([] if cad == "daily"
                                             else list(mh.PRIOR_PRINT_HORIZONS)),
                    "horizons": CADENCE_HORIZONS.get(cad, HORIZONS),
                }
                for opt in ("note", "display", "n_mkt"):
                    if spec.get(opt) is not None:
                        meta[key][opt] = spec[opt]
                if spec.get("verified"):
                    meta[key]["verification"] = spec["verified"]
                meta[key]["probe_verified"] = spec.get("verified") or "unchecked"

        # ---------------- ECONOMICS series ---------------------------------
        # live_hist: each symbol's stored history ending at the live print (see
        # _with_live_print); the derived columns below build on these, not on the store
        live_hist = {}
        for key, spec in SERIES.items():
            sym = econ_sym(iso, spec['suffix'])
            rec = econ.get(sym) or {}
            v = rec.get("close")
            v = None if v is None else float(v)
            hist = _with_live_print(store.get(sym), v, rec, spec)
            live_hist[sym] = hist
            if spec.get("internal"):
                r[key] = v
                continue
            lo_hi = spec.get("band")
            if spec.get("derived_from_history"):
                # The scanner level here is the raw absolute or the raw survey
                # index; what ships is the transform, so the band applies to THAT.
                hist = (_z_series(hist) if key in ("cons_conf", "bus_conf")
                        else _yoy_series(hist))
                v = (common.rnd(float(hist.iloc[-1]), 2)
                     if hist is not None and len(hist) else None)
            # band-check; drop rather than ship a repointed series
            if v is not None and lo_hi and not (lo_hi[0] <= v <= lo_hi[1]):
                dropped.append(f"{m}.{key}={v}")
                v = None
            ship(key, spec, v, hist, rec=rec,
                 source="ECONOMICS:{ISO}" + spec["suffix"])

        # EXTERNAL DEBT: the vendor is INCONSISTENT about the currency of this
        # one series. Japan's is in yen (761 trillion), Hong Kong's in HKD — but
        # India's, Korea's and Taiwan's are already in USD. Assuming local
        # currency everywhere gave India 0.2% of GDP against a true ~19% and
        # Korea 0.0% against ~43%, which is exactly the kind of quietly absurd
        # number a dashboard prints forever without anyone checking.
        # So both readings are computed and the one landing in a plausible band
        # wins, with the basis recorded on the row rather than assumed. Every
        # market resolves unambiguously: the rejected reading is always off by
        # the FX rate, i.e. by one to three orders of magnitude, never a close call.
        ed, gdp = r.pop("_ext_debt_lcl", None), r.get("gdp_usd")
        r["ext_debt_gdp"], r["ext_debt_basis"], ed_div = None, None, None
        if ed and gdp:
            lo, hi = 10.0, 800.0           # % of GDP; below 10 is a unit error
            loc = round(100 * (ed / rate) / gdp, 1) if rate else None
            usd = round(100 * ed / gdp, 1)
            if loc is None or max(loc, usd) / max(min(loc, usd), 1e-9) < 2.0:
                # The two readings are within 2x of each other, so the currency
                # is near parity with the dollar (EUR, GBP, CHF, CAD, SGD) and
                # the choice barely matters. Take the documented default.
                if loc is not None and lo <= loc <= hi:
                    r["ext_debt_gdp"], r["ext_debt_basis"], ed_div = loc, ccy, rate
                elif lo <= usd <= hi:
                    r["ext_debt_gdp"], r["ext_debt_basis"], ed_div = usd, "USD", 1.0
            else:
                # A real FX-scale currency: the two readings are far apart, so
                # exactly one of them should be plausible. If BOTH are — or
                # NEITHER is — the heuristic cannot tell which the vendor meant,
                # and a guess here is a wrong number that nobody will re-check.
                # Blank it. Added 2026-08-30 after Denmark shipped 7.1% of GDP
                # against a real ~110%: the old rule took the first candidate in
                # a 5-800% band, and Denmark's dollar reading landed inside it.
                inband = [(v, b, d) for v, b, d in ((loc, ccy, rate), (usd, "USD", 1.0))
                          if v is not None and lo <= v <= hi]
                if len(inband) == 1:
                    r["ext_debt_gdp"], r["ext_debt_basis"], ed_div = inband[0]

        # The ratio's HISTORY, on the basis the level resolved to: the absolute
        # series over nominal GDP carried forward from its annual print.
        ed_hist = live_hist.get(f"ECONOMICS:{iso}ED", store.get(f"ECONOMICS:{iso}ED"))
        gdp_hist = live_hist.get(f"ECONOMICS:{iso}GDP", store.get(f"ECONOMICS:{iso}GDP"))
        ratio_hist = None
        if ed_hist is not None and gdp_hist is not None and ed_div:
            g = mh.align_monthly_to_daily(ed_hist.index, gdp_hist)
            if g is not None:
                ratio_hist = (100.0 * (ed_hist / ed_div) / g).dropna()
        ship("ext_debt_gdp", DERIVED["ext_debt_gdp"], r["ext_debt_gdp"], ratio_hist,
             source="ECONOMICS:{ISO}ED ÷ ECONOMICS:{ISO}GDP")

        # TRADE BALANCE: the same currency trap as external debt. India, Korea,
        # Taiwan and China publish trade in DOLLARS and the vendor ships it that
        # way (INBOT −26.9bn, CNBOT +119bn on 2026-09-25); dividing those by the
        # local cross printed India at −$0.3bn a month and China at $17.7bn.
        # Everyone else reports in local currency.
        bot = r.pop("_bot_lcl", None)
        bot_div = 1.0 if iso in BOT_USD_ISO else rate
        r["bot_usd_bn"] = round(bot / bot_div / 1e9, 1) if bot and bot_div else None
        bot_hist = live_hist.get(f"ECONOMICS:{iso}BOT", store.get(f"ECONOMICS:{iso}BOT"))
        ship("bot_usd_bn", DERIVED["bot_usd_bn"], r["bot_usd_bn"],
             (bot_hist / bot_div / 1e9) if bot_hist is not None and bot_div else None,
             source="ECONOMICS:{ISO}BOT")

        gdp_h = live_hist.get(f"ECONOMICS:{iso}GDP", store.get(f"ECONOMICS:{iso}GDP"))
        r["gdp_usd_tn"] = round(r["gdp_usd"] / 1e12, 2) if r.get("gdp_usd") else None
        ship("gdp_usd_tn", DERIVED["gdp_usd_tn"], r["gdp_usd_tn"],
             (gdp_h / 1e12) if gdp_h is not None else None,
             source="ECONOMICS:{ISO}GDP")

        # ---------------- sovereign curve ----------------------------------
        # VENDOR BAD PRINTS (2026-09-25). Every tenor is despiked before any
        # change is taken (TVC:NL02Y printed 9.35% for one session between 3.22%
        # and 3.24%), and a tenor whose last 60 sessions — or whose live print
        # against the newest stored close — carry a >=100bp one-session step
        # ships its level with a `<key>_suspect` reason and its whole change
        # block NULLED: TVC:TW10Y went 1.92% -> 3.34% overnight on 2026-09-24,
        # a vendor re-point that otherwise reads as a +150bp month and tops the
        # borrowing verdict. yield_guard holds the rule; the Home lens and QA
        # C17 use the same one.
        cv, hist, sus = {}, {}, {}
        for t in TENORS:
            rec = curve.get(f"TVC:{iso}{t}") or {}
            v = rec.get("close")
            cv[t] = round(float(v), 3) if v is not None and 0 <= float(v) < 60 else None
            raw = store.get(f"TVC:{iso}{t}")
            hist[t] = yg.despike(raw) if raw is not None else None
            step = yg.recent_step(hist[t], live=cv[t], live_date=_asof(rec, hist[t]))
            if step:
                sus[t] = yg.note(step, tail="its changes are withheld")
            spec = S(label=f"{t.lstrip('0')} yield", unit="%", chg="diff_bp",
                     cadence="daily", family="curve", good="down",
                     verified="TVC 01Y and longer are real yields (03M is a "
                              "discount price and is excluded)",
                     n_mkt=TENOR_MARKETS.get(t))
            ship(f"c_{t}", spec, cv[t], hist[t], rec=rec,
                 source="TVC:{ISO}" + t)
        r["curve"] = cv

        h10, h02, h30 = (hist.get(t) for t in ("10Y", "02Y", "30Y"))
        r["slope_10_2"] = (round(cv["10Y"] - cv["02Y"], 3)
                           if cv.get("10Y") is not None and cv.get("02Y") is not None else None)
        ship("slope_10_2", DERIVED["slope_10_2"], r["slope_10_2"],
             (h10 - h02).dropna() if h10 is not None and h02 is not None else None,
             source="TVC:{ISO}10Y − TVC:{ISO}02Y")
        r["slope_30_10"] = (round(cv["30Y"] - cv["10Y"], 3)
                            if cv.get("30Y") is not None and cv.get("10Y") is not None else None)
        ship("slope_30_10", DERIVED["slope_30_10"], r["slope_30_10"],
             (h30 - h10).dropna() if h30 is not None and h10 is not None else None,
             source="TVC:{ISO}30Y − TVC:{ISO}10Y")

        # real 10-year — the number that actually compares across borders, since
        # a 6.9% Indian nominal yield beside 4.5% inflation is not a high rate
        r["real_10y"] = (round(cv["10Y"] - r["cpi_yy"], 2)
                         if cv.get("10Y") is not None and r.get("cpi_yy") is not None else None)
        cpi_hist = live_hist.get(f"ECONOMICS:{iso}IRYY", store.get(f"ECONOMICS:{iso}IRYY"))
        real_hist = None
        if h10 is not None and cpi_hist is not None:
            aligned = mh.align_monthly_to_daily(h10.index, cpi_hist)
            if aligned is not None:
                real_hist = (h10 - aligned).dropna()
        ship("real_10y", DERIVED["real_10y"], r["real_10y"], real_hist,
             source="TVC:{ISO}10Y − ECONOMICS:{ISO}IRYY")

        pol_hist = live_hist.get(econ_sym(iso, "INTR"), store.get(econ_sym(iso, "INTR")))
        rp_hist = None
        if pol_hist is not None and cpi_hist is not None:
            idx = pol_hist.index.union(cpi_hist.index)
            rp_hist = (pol_hist.reindex(idx).ffill() - cpi_hist.reindex(idx).ffill()).dropna()
        r["real_policy"] = (common.rnd(r["policy"] - r["cpi_yy"], 2)
                            if r.get("policy") is not None and r.get("cpi_yy") is not None
                            else None)
        ship("real_policy", DERIVED["real_policy"], r["real_policy"], rp_hist,
             source="ECONOMICS:{ISO}INTR − ECONOMICS:{ISO}IRYY")

        # a flagged tenor withholds its own changes and those of every column
        # built on it (the slopes, the real 10Y)
        legs = {**{f"c_{t}": (t,) for t in TENORS},
                "slope_10_2": ("10Y", "02Y"), "slope_30_10": ("30Y", "10Y"), "real_10y": ("10Y",)}
        for key, ts in legs.items():
            why = next((sus[t] for t in ts if t in sus), None)
            if why and key in chg_all:
                r[f"{key}_suspect"] = (why if key == f"c_{ts[0]}"
                                       else f"TVC:{iso}{next(t for t in ts if t in sus)} has a " + why)
                chg_all[key] = {h: None for h in chg_all[key]}
        if sus:
            print(f"  ! {m}: " + "; ".join(f"TVC:{iso}{t} {w}" for t, w in sus.items()))

        # ---------------- attach the change blocks -------------------------
        for key in chg_all:
            r[f"{key}_asof"] = asof_all.get(key)
            r[f"{key}_chg"] = chg_all[key]
            r[f"{key}_chg_basis"] = basis_all[key]
            r[f"{key}_chg_kind"] = kind_all[key]
        rows[m] = r

    if dropped:
        print("  ! outside sanity band, dropped: " + ", ".join(dropped))
    live = sum(1 for r in rows.values() if r.get("gdp_usd"))
    print(f"  {live}/{len(names)} markets carry GDP")
    if live < len(names) * 0.6:
        raise RuntimeError(f"only {live}/{len(names)} markets returned GDP — "
                           "TradingView is throttling; refusing to overwrite")

    reconcile_gdp(rows)
    verdicts = build_verdicts(rows)
    payload = {
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": METHOD,
        "horizons": HORIZONS,
        "series_meta": meta,
        "verdicts": verdicts,
        "markets": rows,
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"  wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB, "
          f"{len(meta)} series, {len(verdicts)} horizons with verdicts)")
    return rows


# ---------------------------------------------------------------------------
# ONE GDP PER COUNTRY, ACROSS BOTH FACES OF THE TAB (2026-09-04).
#
# The Macro tab shows nominal GDP twice and got it from two places. The 🌐
# Countries face divides covered market cap by gdp.json (World Bank current US$,
# with a stated DGBAS constant for Taiwan, which is not a World Bank reporter);
# the ⚙ Gauges face prints ECONOMICS:{ISO}GDP straight off the vendor feed. For
# nineteen markets the two agree to the rounding — the vendor is republishing the
# same national accounts — and for Taiwan they did not: the ECONOMICS series
# stops at the 2021 print, $774.7bn, so the gauge read a four-year-old economy
# while Cap/GDP two clicks away divided by $855bn. That is 9.4%, and it lands on
# every ratio built off the level here: external debt / GDP most of all.
#
# So the level is reconciled to gdp.json whenever gdp.json's print is NEWER —
# never on disagreement alone, because a live vendor revision should win over a
# World Bank figure a year behind it. Only the LEVEL moves. The change ladder
# (gdp_usd_chg and its bases) stays on the vendor's own history, since that is
# the series the horizons were measured on and re-basing percentage changes onto
# a level from a different source would be the more subtle lie. `gdp_usd_src`
# records which way each row resolved so the tab can say so.
# ---------------------------------------------------------------------------
GDP_RECONCILE_KEYS = ("gdp_usd", "gdp_usd_tn")


def reconcile_gdp(rows):
    """Pin gdp_usd to gdp.json where that source carries the fresher print."""
    cache = (gdp_wb.load() or {}).get("markets") or {}
    fixed, vendor = [], {}
    for m, r in rows.items():
        ref = cache.get(m) or {}
        lvl, year = ref.get("gdp_usd"), str(ref.get("gdp_usd_year") or "")
        if not lvl or not year.isdigit():
            continue
        have, asof = r.get("gdp_usd"), str(r.get("gdp_usd_asof") or "")
        # The vendor's print year, from its as-of date; no as-of means no claim.
        vend_year = asof[:4] if asof[:4].isdigit() else ""
        # A STATED level (Taiwan, 2026-11-06): gdp.py adopts the vendor's
        # print from gdp_vendor.json on its next run, so this face is always
        # pinned to gdp.json — when TradingView posted Taiwan's 2025 print
        # ($920.6bn vs a stated $855bn) the two faces split and C14 blocked
        # the publish. Keep the vendor's own figure for gdp.py first.
        stated = bool(ref.get("stated"))
        if stated and have and vend_year:
            vendor[m] = {"gdp_usd": float(have), "asof": asof}
        if not stated and vend_year and int(vend_year) >= int(year):
            r.setdefault("gdp_usd_src", "ECONOMICS:{ISO}GDP")
            continue
        r["gdp_usd"] = float(lvl)
        r["gdp_usd_tn"] = round(float(lvl) / 1e12, 2)
        r["gdp_usd_asof"] = f"{year}-12-31"
        r["gdp_usd_src"] = ref.get("source") or "gdp.json"
        # Ratios divided by the stale level upstream have to follow it.
        for key in ("ext_debt_gdp",):
            if r.get(key) is not None and have:
                r[key] = round(r[key] * have / float(lvl), 1)
        fixed.append(f"{m} {(have or 0)/1e12:.3f}->{float(lvl)/1e12:.3f}tn "
                     f"({vend_year or '?'}->{year})")
    if vendor:
        (gdp_wb.VENDOR).write_text(json.dumps(
            {"as_of": datetime.now().isoformat(timespec="seconds"),
             "markets": vendor}, indent=1))
    if fixed:
        print("  GDP reconciled to gdp.json: " + ", ".join(fixed))
    else:
        print("  GDP: every market already on the fresher print")
    return rows


def reconcile_only():
    """Re-apply reconcile_gdp to the country_macro.json already on disk.

    The fetch is a few hundred throttled scanner calls; a denominator fix does
    not need any of them. This rewrites the file in place from itself.
    """
    payload = json.loads(OUT.read_text())
    reconcile_gdp(payload.get("markets") or {})
    payload["method"] = METHOD
    OUT.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"  rewrote {OUT}")


# ---------------------------------------------------------------------------
# VERDICTS. The owner's standing directive is that a board leads with a read,
# not a grid: which markets' borrowing costs are rising fastest, where inflation
# is cooling, where debt is building, where growth is slowing. Each line ranks
# the three biggest moves in each direction for the active horizon, and a line
# is only emitted when at least MIN_VERDICT_MARKETS markets have that change —
# a "fastest riser" chosen out of four markets is noise dressed as a finding.
# ---------------------------------------------------------------------------
VERDICT_LINES = {
    "borrowing": ("c_10Y", "10Y Δ bp", "rising", "falling"),
    "inflation": ("cpi_yy", "CPI Δ pp", "heating", "cooling"),
    "debt":      ("govt_debt_gdp", "govt debt/GDP Δ pp", "building", "deleveraging"),
    "growth":    ("gdp_yy", "GDP growth Δ pp", "accelerating", "slowing"),
}


def build_verdicts(rows, top=3):
    out = {}
    for h in HORIZONS:
        block = {}
        for name, (key, metric, up, down) in VERDICT_LINES.items():
            vals = [(m, r.get(f"{key}_chg", {}).get(h)) for m, r in rows.items()]
            vals = [(m, v) for m, v in vals if v is not None]
            if len(vals) < MIN_VERDICT_MARKETS:
                continue
            vals.sort(key=lambda t: t[1], reverse=True)
            block[name] = {
                "rising": [[m, v] for m, v in vals[:top] if v > 0],        # sign-restricted: never pad a side with the wrong sign
                "falling": [[m, v] for m, v in vals[-top:][::-1] if v < 0],
                "metric": metric, "up_label": up, "down_label": down,
                "n_markets": len(vals),
                # The shortlist is the extremes of a ranking, so when every
                # market moved the same way the bottom three are the SLOWEST
                # risers, not fallers. These two counts let the strip say so.
                "n_up": sum(1 for _, v in vals if v > 0),
                "n_down": sum(1 for _, v in vals if v < 0),
            }
        if block:
            out[h] = block
    return out


METHOD = (
    "Per-country macro from the TradingView ECONOMICS feed plus the TVC sovereign "
    "curve. Government and household debt are ratios as published; external debt is "
    "an absolute in local currency, converted at the live cross and expressed against "
    "USD GDP. The curve starts at 1Y because the 3M symbol serves a discount price "
    "rather than a yield. CHANGES (v2, 2026-09-03) come from data/macro_history.parquet, "
    "seeded from the TradingView chart websocket and appended nightly: the sovereign "
    "tenors are daily series, so a horizon is a bar count (1D=1, 1M=21, 12M=252, "
    "60M=1260 sessions, the FX board's ladder) and the change is a level difference in "
    "basis points; every ECONOMICS series prints monthly, quarterly or annually, so "
    "12M-60M compare the latest print with the newest print at least N years older "
    "(percentage points, chg_kind 'calendar') and 1D-6M carry the change against the "
    "PREVIOUS PRINT (chg_kind 'prior_print') — a monthly CPI has no one-day change. "
    "series_meta[key].horizons lists the chips that mean anything for each column. "
    "Levels that are national absolutes or index bases (M2, FX reserves, terms of "
    "trade) ship as percent changes or growth rates rather than comparable levels, and "
    "the two confidence surveys ship as z-scores against their own five-year history "
    "because their raw scales are incompatible across countries (the US business "
    "series is the ISM PMI; nobody else's is a PMI). verdicts ranks the three largest "
    "moves in each direction per horizon for borrowing cost, inflation, debt and "
    "growth, and is omitted for any horizon with fewer than 8 markets of data. "
    "GDP (v3, 2026-09-04) is pinned to gdp.json — the same nominal figure the "
    "Countries face divides market cap by — wherever that source carries a newer "
    "print than the ECONOMICS series, so the two faces of this tab cannot show "
    "the country two different sizes; gdp_usd_src names the winner per row and "
    "the change ladder stays on the vendor's own history. "
    "BAD PRINTS (v4, 2026-09-25): every sovereign tenor is despiked (a bar >=100bp "
    "from both neighbours in the same direction is dropped) before any change is "
    "taken, and a tenor with a >=100bp one-session step in its last 60 sessions, or "
    "a live print >=100bp from the newest stored close, keeps its level but ships "
    "<key>_suspect and a null change block, as do the slopes and real 10Y built on it. "
    "LIVE PRINT (v5, 2026-10-25): every non-daily series' change is taken on its stored "
    "history WITH the scanner's live print appended at its own period (a same-period "
    "print replaces the stored bar), so the level and the end of its change are the same "
    "print; the store had been running one or two monthly prints behind the scanner, "
    "which ended Δ12M two prints early. The real 10Y, the real policy rate and the "
    "external-debt and trade ratios are built on those same live-ended histories."
)


if __name__ == "__main__":
    if "--reconcile-only" in sys.argv:
        reconcile_only()
    else:
        build()
