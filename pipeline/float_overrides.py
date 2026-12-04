"""Free-float overrides for lines where TradingView serves NO float at all.

`float_shares_percent_current` is 97-100% populated, and every weight on the
dashboard (Wt %, Mkt %, the top-constituent tips) is float-adjusted off it. A
null is filled as 100% float downstream (engine_rotation fills mcap_ff with
mcap), which is harmless for a widely held name and badly wrong for a
state-controlled one. China Mobile is the case that made this table exist
(2026-09-17): 4.7% of the Hong Kong tape, null float on TradingView, parent
holding ~70% — read as fully investable it added ~2 points to Hong Kong
Communication Services.

Rules for adding a row:
  * only when TradingView's value is NULL — this table never overrides a served
    number (known vendor errors like LICI's 10% are left alone on purpose, see
    MARKET_WEIGHT_SPEC.md);
  * only for a line that matters to a total (qa_checks C16 flags any kept line
    >=1% of its market's cap with a null float and no entry here);
  * the value is the float of THAT LINE'S share class (the Hong Kong line of
    China Mobile, not the company), with source and as-of date in the comment.
Nulls on widely held names (Bayer, Comcast, PayPal) are left to the 100% fill.
"""

FLOAT_OVERRIDES = {
    # symbol: float_pct  # reason — source, as-of
    # China Mobile, Hong Kong line. 21,644,606,612 issued less 758,622,860 RMB
    # (A) shares on TradingView = 20,885,983,752 Hong Kong Shares, of which
    # China Mobile Hong Kong (BVI) — the state parent CMCC — holds
    # 14,890,116,842 (68.79% of the company); no other 5% holder. Float of the
    # HK class = 5,995,866,910 / 20,885,983,752 = 28.7%. Source: China Mobile
    # Annual Report 2025, Report of the Directors, substantial shareholders as
    # at 31 Dec 2025. TradingView serves null for this line (the A line's
    # 99.9% is the RMB class's own float and is right for that line).
    "0941.HK": 28.7,
}


def float_for(symbol, current):
    """TradingView's float when it served one, else the override, else None."""
    if current is not None:
        try:
            if float(current) == float(current):   # not NaN
                return current
        except (TypeError, ValueError):
            pass
    return FLOAT_OVERRIDES.get(symbol)
