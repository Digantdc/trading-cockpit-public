# M-009 — Option pricing models (Option Pricer) — Development Document

**Model ID** M-009 · **Name** Option pricing models — Option Pricer · **Version** v1 · **Owner/Developer** Digant
**Date** 2026-08-30 · **Status** production (pricing only, no edge claimed) · **Materiality** Low
**Complexity** Medium · **Code** `pipeline/engine_option_models.py` + `pipeline/optmodels.py`

## 1. Purpose & use
Convert an option's dollar price into comparable numbers — implied vol, greeks, a fitted smile, an
implied risk-neutral density, an earnings-jump split, a realised-vol read — for every US single name
with a sampled chain. Five faces (Pricer / Smile / Event / Density / Edge) sit on the Option Pricer tab.
This is a reference a trader reads before choosing a structure elsewhere: Options Picks (M-005) and
the Strategy Board (M-008) each carry independent pricing math and do not import this engine.

## 2. Business need
A pricing model is a ruler and a risk calculator, not a forecaster: it converts a dollar price into
an implied vol so two different contracts become comparable, and it states what a position is
exposed to. Without it, options numbers would be quoted in incompatible units, and American,
dividend-paying names would be priced with the wrong (European, continuous-yield) formula.

## 3. Data & inputs
Per symbol per day: the IBKR per-contract chain (`data/options_raw/*.json` — strike, bid/ask, IV,
OI; a live snapshot, not point-in-time), the TradingView 13-week bill for the risk-free rate
(falls back to the 2-year, then to 0.0, always stated as `r_free_src`), the TradingView scanner's
real ex-dividend schedule (declared for 424 of 607 names; the rest projected one quarter on from
the most recent ex-date), and ~2,500 daily OHLCV closes for the Yang-Zhang estimator.

## 4. Methodology
**Pricer**: Bjerksund-Stensland (2002) American value vs Black-Scholes European, at the real
risk-free rate; calls use the real discrete ex-dividend schedule via Black's approximation, because
a continuous yield prints 0% early-exercise value for every payer. **Smile**: weighted quadratic in
log-moneyness fitted to OTM strikes only, weights `sqrt(OI)`, wings held flat beyond the observed
strikes. **Density**: Breeden-Litzenberger second derivative of the fitted call curve, on a
`[0.3x, 3.0x]` grid. **Event**: scheduled-date jump decomposition across the two expiries straddling
earnings, null unless their earnings counts differ. **Edge**: Yang-Zhang realised vol vs
close-to-close, and empirical ±10% frequency at the near-expiry horizon vs the risk-neutral
probability. The engine's own words: "NOTHING HERE HAS A MEASURED FORWARD BASE RATE."

## 5. How built
`pipeline/optmodels.py` holds every pure pricing/statistics function plus its own self-test
(`python3 optmodels.py`, zero project imports). `pipeline/engine_option_models.py::build_row()`
joins the chain, the risk-free rate, the dividend schedule and the OHLCV panel per symbol and
writes `web/data/models.json`. Constant: `QUARTER_DAYS` 91.31. The inventory shorthand "CRR"
refers to `lr_american()`, a Leisen-Reimer binomial tree used only inside the self-test as a
cross-check against the production Bjerksund-Stensland approximation — it is not called in the
live pipeline.

## 6. Assumptions
Bjerksund-Stensland is an accurate American approximation (checked only against the binomial
cross-check, not a market price). A dividend date projected one quarter forward is a good proxy
when undeclared (measured: median error 1 day, p90 8 days, n=178). The smile's wings are held flat
rather than extrapolated. Greeks and the American premium share the same implied vol the
smile/density faces use, with no separate calibration layer. Dividends default to zero absent a
yield or schedule.

## 7. Limitations
Smile, Density and Event populate on only 20-23% of names — the per-contract book has persisted a
few sessions and coverage, not the maths, is the binding constraint. No face has been checked
against a realised outcome, only against textbook values and a second pricing method. The binomial
cross-check runs offline only. An `r=0` fallback silently understates every American premium and
discount factor when the macro board is unavailable. The smile fit uses OTM strikes only and can be
noisy on names with few listed strikes in the sampled chain.

## 8. Testing done
Self-test suite (`python3 optmodels.py`): Black-Scholes vs textbook (call 10.4506, put 5.5735, tol
1e-3); put-call parity (tol 1e-6); IV round-trip (tol 1e-4); American ≥ European (strict for a
dividend payer); Leisen-Reimer vs Bjerksund-Stensland agreement (tol 0.05); smile fit recovers a
known synthetic quadratic; Breeden-Litzenberger on a flat smile returns the lognormal density.
Dividend-date projection checked against 178 names carrying both a declared and a projectable date.
No forward P&L or realised-outcome test exists.

## 9. Performance
Self-test suite: all checks pass. Dividend-date projection error: median 1 day, p90 8 days (n=178).
Smile/Density coverage: ~20% of names. Event coverage: ~23%. Pre-fix (2026-08-14 file): of 567
IV-bearing rows, 512 carried only a single 30-day model IV with no strike dimension and 55 were
chain-derived (`term_slope` 1%, `skew` 2%, `skew_25d`/`call_wing` 0% populated) — the capture fix
landed 2026-08-29. Forward edge claimed: none.

## 10. Classification reasoning (T0–T3)
**T0**: yes — smile regression, a Breeden-Litzenberger density and a jump decomposition are well
past simple arithmetic. **T1**: yes — the smile fit and the dividend-date projection estimate
unobserved quantities (an IV at an unsampled strike; a corporate action that has not been declared).
**T2**: yes — Black-Scholes and the American-exercise approximation are theoretical constructs that
could be (and for European pricing on dividend payers, demonstrably are) wrong. **T3**: yes — a
trader reads Smile/Density/Event to judge whether a specific contract looks rich or cheap before
trading. All four pass ⇒ **model**, subtype **structural** (the smile fit is refit fresh to data
every run; `fitted_to_data = true`, but nothing persists between runs).

## 11. Frequency & operations
Scored daily inside the `run_options.sh` ladder, after `engine_options_ibkr.py` writes
`options.json` and the raw chain files. Data refresh daily. Retrain: n/a (no fitted parameters) —
the smile fit and dividend-date projection are re-estimated fresh every run, nothing persists.
Revalidation every 24 months. Monitoring: coverage of the three thin faces (Smile/Density/Event) is
the practical signal, since coverage rather than model choice is the binding constraint; the
self-test suite is independent of live data and should stay green on every change.

## 12. Change log
- **2026-08-30 (v1)**: discrete dividends made real (TradingView's `dividend_ex_date_recent` /
  `upcoming` / `dividends_per_share_fq`) in place of a continuous yield; the `probe_live_options()`
  bug that gated an entire run to delayed data off one hardcoded symbol (NVDA) was fixed, and
  per-contract IV inversion was verified at ~95% of contracts filling on a live test chain.
