# M-009 — Option pricing models (Option Pricer) — Validation Report

**Model ID** M-009 · **Version validated** v1 · **Validator** In-engine self-test review (Digant)
**Date** 2026-08-30 · **Rating** FIT FOR PURPOSE

## 1. Scope
Review of the pricing, greeks, smile, density, event and realised-vol logic in
`pipeline/optmodels.py` and `pipeline/engine_option_models.py`. This is an in-engine self-test
review — comprehensive against textbook values and a second pricing method — not an independent
third-party replication, and it includes no test of any face against a realised market or P&L
outcome, because none of these faces claims to forecast one.

## 2. Replication / evidence reviewed
`optmodels.py`'s self-test block (`python3 optmodels.py`); `engine_option_models.py` header and
`build_row()`; `OPTIONS_PRICING_MODELS.md` (the coverage/capture-failure narrative and its
2026-08-29 fix); `valuation-models/OPTION_MODELS_ASSESSMENT.md` ("no pricing model makes money; the
volatility forecast and the premium do"). No code was independently re-run outside the project.

## 3. Findings by severity
**Medium (2)**
1. Smile, Density and Event populate on only 20-23% of names. The per-contract book has persisted
   a few sessions; this is a data-capture limitation, not a modelling defect, but it means three of
   five faces are unusable for most of the option universe today. *Change needed*: widen capture
   before promoting either face beyond a reference read (condition C1).
2. The `r=0` risk-free fallback (macro board unavailable) is recorded on the output as
   `r_free_src` but not otherwise flagged; a reader could mistake a data outage for a deliberate
   zero-rate assumption. *Change needed*: surface the flag wherever a pricer output is shown
   (condition C2).

**Low (3)**
1. The Leisen-Reimer binomial cross-check runs only in the offline self-test; a production reader
   has no visibility into how closely the live Bjerksund-Stensland price would track it.
2. No sensitivity analysis has been run on `QUARTER_DAYS`, the smile's OTM-only strike filter, or
   the `[0.3x, 3.0x]` density grid.
3. Solo-owner development; the self-test suite is a strong internal control, but no second-person
   code review has occurred.

**High**: none.

## 4. Rating
**FIT FOR PURPOSE.** As a pricing and risk calculator — not a forecaster, and it never claims to be
one — the self-test suite is comprehensive and passes, and the one empirically-checked estimation
step (the dividend-date projection) is accurate to a median 1 day. The rating is bounded by
coverage, not by any known defect: Smile/Density/Event are correct where they populate, and simply
do not populate everywhere yet.

## 5. Reliance
**May use**: the pricing, greeks and dividend-adjusted American premium as correctly implemented
arithmetic; the Event face's earnings-jump split where it populates (23% of names) as a
decomposition of an already-observed price gap; the self-test suite as ongoing evidence the
arithmetic stays correct. **May not use**: any face as a forecast of future volatility or direction;
Smile, Density or Event for a name outside the ~20-23% that currently populate; `r=0` as a
deliberate rate assumption rather than a data-outage signal; the binomial cross-check as something
that runs in production (it does not).

## 6. Conditions
- **C1** (open): widen per-contract book capture so Smile/Density/Event coverage rises materially
  above 20-23% before either face is promoted beyond a reference read.
- **C2** (open): surface `r_free_src` (or an equivalent flag) wherever a pricer output is shown.
- **C3** (done, standing practice): keep the self-test suite green on every change to
  `optmodels.py`; treat a failure as a release blocker.

## 7. Next-validation trigger
Scheduled: 24 months from 2026-08-30, or sooner if Smile/Density/Event coverage crosses a
materially higher threshold (at which point a use-case-specific validation of those three faces,
not just the Pricer/Edge faces, becomes appropriate), or if the self-test suite ever fails on a
change to `optmodels.py`.
