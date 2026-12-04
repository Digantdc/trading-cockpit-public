"""How often does anything actually sustain high free-cash-flow growth?

THE QUESTION THIS ANSWERS, and why it is worth 30 HTTP calls: every forward DCF
ends with someone typing a growth rate. "This company will compound free cash
flow at 25%" is the load-bearing assumption in the whole exercise, and it is
normally asserted rather than priced. It has a BASE RATE, the base rate is
knowable from public filings, and without it an upside number is unpriced.

METHOD, deliberately crude and therefore hard to argue with:
  * SEC XBRL `frames`, one call per concept per year - every filer at once.
  * FCF = operating cash flow - capital expenditure, annual, CY2018..CY2025.
  * 7-year CAGR for names with positive FCF at both ends.
  * PERSISTENCE: split the window. Bucket each company on its 2018->2021 CAGR,
    then ask what it did over 2021->2025. That transition matrix is the number
    a growth claim should be multiplied by.

THE BIAS, MEASURED RATHER THAN DISCLAIMED: this is survivorship-affected by
construction. A company that went bankrupt, was acquired or delisted between
2018 and 2025 has no CY2025 frame, so it silently leaves the sample - and it
leaves from the LOSING side far more often than the winning one. The attrition
rate is printed so the persistence figures can be read as an UPPER BOUND. They
are the best case, and the real one is worse.

Run: python3 pipeline/study_fcf_persistence.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_valuation as V

YEARS = list(range(2018, 2026))
OCF = ["NetCashProvidedByUsedInOperatingActivities",
       "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment",
         "PaymentsToAcquireProductiveAssets",
         "PaymentsToAcquirePropertyPlantAndEquipmentExcludingInterestCapitalized"]
BUCKETS = [(-np.inf, 0, "shrinking"), (0, 0.10, "0-10%"), (0.10, 0.25, "10-25%"),
           (0.25, 0.50, "25-50%"), (0.50, np.inf, ">50%")]


def coalesce(tags, period):
    """First tag that filed wins, per CIK - same convention as the main file."""
    out = {}
    for t in tags:
        for cik, val in V.frame(t, "USD", period).items():
            out.setdefault(cik, val)
    return out


def cagr(a, b, yrs):
    """Only defined when BOTH ends are positive. A CAGR through zero is not a
    growth rate, it is a sign change wearing one."""
    ok = (a > 0) & (b > 0)
    return ((b / a) ** (1 / yrs) - 1).where(ok)


def bucket(s):
    out = pd.Series(pd.NA, index=s.index, dtype="object")
    for lo, hi, name in BUCKETS:
        out[(s > lo) & (s <= hi)] = name
    return out


def main():
    fcf = {}
    for y in YEARS:
        ocf = coalesce(OCF, f"CY{y}")
        cap = coalesce(CAPEX, f"CY{y}")
        both = set(ocf) & set(cap)
        fcf[y] = pd.Series({c: ocf[c] - cap[c] for c in both}, dtype="float64")
        print(f"  CY{y}: OCF {len(ocf):>5} · capex {len(cap):>5} · FCF {len(both):>5}")

    df = pd.DataFrame(fcf)
    ciks = V.cik_map()
    df.index = [ciks.get(int(c), int(c)) for c in df.index]

    n0 = df[YEARS[0]].notna().sum()
    survived = (df[YEARS[0]].notna() & df[YEARS[-1]].notna()).sum()
    print(f"\nATTRITION: {n0:,} filers reported CY{YEARS[0]}, {survived:,} still "
          f"reported CY{YEARS[-1]} — {100 * (1 - survived / n0):.1f}% left the tape. "
          "Everything below is measured on the survivors and is therefore an UPPER BOUND.")

    g7 = cagr(df[2018], df[2025], 7).dropna()
    print(f"\n7-YEAR FCF CAGR, CY2018→CY2025, {len(g7):,} companies with positive "
          "free cash flow at both ends")
    for q in [10, 25, 50, 75, 90, 95, 99]:
        print(f"  {q:>2}th percentile   {100 * g7.quantile(q / 100):>7.1f}%")
    for bar in [0.10, 0.15, 0.20, 0.25, 0.30]:
        n = (g7 >= bar).sum()
        print(f"  sustained >= {100 * bar:>2.0f}% for seven years: {n:>5} "
              f"({100 * n / len(g7):>4.1f}% of survivors, {100 * n / n0:>4.1f}% of the CY2018 tape)")

    early = cagr(df[2018], df[2021], 3)
    late = cagr(df[2021], df[2025], 4)
    both = pd.DataFrame({"early": early, "late": late}).dropna()
    print(f"\nPERSISTENCE: bucket on CY2018→CY2021, score on CY2021→CY2025 "
          f"({len(both):,} companies)")
    be, bl = bucket(both["early"]), bucket(both["late"])
    tab = pd.crosstab(be, bl, normalize="index") * 100
    order = [b[2] for b in BUCKETS]
    tab = tab.reindex(index=order, columns=order).fillna(0).round(1)
    tab.insert(0, "n", pd.crosstab(be, bl).reindex(order).sum(axis=1))
    print(tab.to_string())

    for lo in ["25-50%", ">50%"]:
        if lo not in tab.index:
            continue
        keep = tab.loc[lo, ["25-50%", ">50%"]].sum()
        print(f"\n  of companies that grew FCF at {lo} over three years, "
              f"{keep:.1f}% still grew above 25% over the next four; "
              f"{tab.loc[lo, 'shrinking']:.1f}% went backwards.")

    print("\nHOW TO USE IT: the share in the last line is the HAIRCUT. A 25% growth "
          "claim in a forward DCF is not a 25% claim, it is a claim about landing in "
          "a bucket that this share of past fast-growers stayed in — before "
          "survivorship, and before the fact that you are picking with less "
          "information than hindsight has.")


if __name__ == "__main__":
    main()
