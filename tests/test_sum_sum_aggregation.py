"""Locks down: COUNTRY_METRICS_AUDIT.md Tier 1 ("wrong numbers that reorder the
board"). `countryAgg()` in web/app.js recombined sector cells into a country row
with a CAP-WEIGHTED ARITHMETIC MEAN of each sector's margin/ROIC/growth ratio.
That is only correct when the metric's own denominator IS market cap (true for
the four price multiples) — for op margin, ROIC, revenue growth and EPS growth
the audit measured it upward-biased in 19 of 20 markets (US op margin 20.2%
board vs 17.0% true, world ROIC 13.9% vs 10.2% true) and reordering 10-19% of
market pairs on the leaderboard. Fixed 2026-09-04 (WAVE_BUILD_STATE W0-1) by
carrying the metric's real denominator (revenue, invested capital, prior-period
revenue/NI) out of `_wtAgg` instead of defaulting every recombination to cap.

THE RULE (COUNTRY_METRICS_AUDIT.md §5): "a metric is a fraction; aggregate it
by summing the numerator and summing the denominator. Never average the
fraction." Op margin -> ΣEBIT / Σrevenue. ROIC -> ΣNOPAT / Σinvested capital.
Growth -> Σnow / Σprior - 1.

This bug lives only in web/app.js (`_wtAgg`, `countryAgg`, `ctryCombine`),
which is JS and not importable here. Per the task's own instruction, this test
encodes the PURE-PYTHON EQUIVALENT of the rule the audit specifies and checks
it algebraically: a denominator-weighted mean of a per-company ratio is exactly
the Sum/Sum pooled truth (a textbook identity: weight_i = denom_i / Sigma(denom)
turns Sigma(weight_i * num_i/denom_i) into Sigma(num_i)/Sigma(denom_i)); a
cap-weighted mean of the same ratios is a different number whenever cap doesn't
track the true denominator, which is exactly the defect the audit measured.

Fixture (hand-built, mirrors the audit's own framing: "a high-margin
small-revenue company beside a low-margin giant"):

    Company A: revenue_prev=8,  revenue=10,   ebit=6,  cap=600   (60% margin, small)
    Company B: revenue_prev=950, revenue=1000, ebit=80, cap=400  (8% margin, giant)

Hand computation --
  pooled margin  = (6+80)/(10+1000)        = 86/1010   = 8.514851...%
  pooled growth  = (10+1000-8-950)/(8+950) = 52/958    = 5.427975...%
"""
import unittest


class SumSumAggregation(unittest.TestCase):
    COMPANIES = [
        {"revenue_prev": 8.0, "revenue": 10.0, "ebit": 6.0, "cap": 600.0},
        {"revenue_prev": 950.0, "revenue": 1000.0, "ebit": 80.0, "cap": 400.0},
    ]

    # ---- the rule under test: three ways to combine a per-company ratio ----
    @staticmethod
    def pooled(rows, num_key, den_key):
        """Sum/Sum -- the correct form. ΣNum / ΣDen."""
        return sum(r[num_key] for r in rows) / sum(r[den_key] for r in rows)

    @staticmethod
    def denominator_weighted_mean(rows, num_key, den_key):
        """Weight each company's own ratio by its share of the TRUE denominator.
        Algebraically identical to `pooled` -- this is the identity the fixed
        `_wtAgg`/`countryAgg` now relies on."""
        total_den = sum(r[den_key] for r in rows)
        return sum((r[den_key] / total_den) * (r[num_key] / r[den_key]) for r in rows)

    @staticmethod
    def cap_weighted_mean(rows, num_key, den_key):
        """The pre-fix bug: every recombination weighted by market cap,
        regardless of what the metric's denominator actually is."""
        total_cap = sum(r["cap"] for r in rows)
        return sum((r["cap"] / total_cap) * (r[num_key] / r[den_key]) for r in rows)

    def test_margin_denominator_weighted_equals_pooled_truth(self):
        """Op-margin analogue: num=ebit, den=revenue. Denominator (revenue)
        weighting must equal Sum(ebit)/Sum(revenue) exactly -- floating-point
        only, no modelling slack."""
        truth = self.pooled(self.COMPANIES, "ebit", "revenue")
        self.assertAlmostEqual(truth, 86.0 / 1010.0, places=12)

        correct = self.denominator_weighted_mean(self.COMPANIES, "ebit", "revenue")
        self.assertAlmostEqual(correct, truth, places=12)

    def test_margin_cap_weighted_disagrees_loudly(self):
        """The historical bug: weighting margin by market cap instead of
        revenue. cap=600/400 does not track revenue=10/1000, so the small
        high-margin company (A) is handed 60% of the weight instead of ~1%,
        and the board number comes out nearly 5x the pooled truth --
        cap-weighted = 0.6*60% + 0.4*8% = 39.2%, against a true 8.51%."""
        truth = self.pooled(self.COMPANIES, "ebit", "revenue")
        buggy = self.cap_weighted_mean(self.COMPANIES, "ebit", "revenue")

        self.assertAlmostEqual(buggy, 0.392, places=9)
        # Not just "different" -- loudly different, as the audit's own upward-
        # bias findings were (op margin read 20.2% board vs 17.0% true, etc).
        self.assertGreater(buggy - truth, 0.25)

    def test_growth_weighted_by_prior_period_base_equals_pooled_growth(self):
        """Rev-growth analogue: a % change weighted by its OWN prior-period
        base equals the pooled growth rate. This is the telescoping identity
        the audit cites for Rev G / EPS G:
            Sigma(prev_i/Sigma(prev) * (now_i/prev_i - 1))
          = Sigma(now_i - prev_i) / Sigma(prev)
          = (Sigma(now) - Sigma(prev)) / Sigma(prev)   =  pooled growth
        """
        prior_total = sum(r["revenue_prev"] for r in self.COMPANIES)
        now_total = sum(r["revenue"] for r in self.COMPANIES)
        pooled_growth = (now_total - prior_total) / prior_total
        self.assertAlmostEqual(pooled_growth, 52.0 / 958.0, places=12)

        prior_weighted_growth = sum(
            (r["revenue_prev"] / prior_total) * (r["revenue"] / r["revenue_prev"] - 1.0)
            for r in self.COMPANIES
        )
        self.assertAlmostEqual(prior_weighted_growth, pooled_growth, places=12)

    def test_growth_cap_weighted_disagrees_loudly(self):
        """Same bug on growth: cap-weighting instead of prior-period-revenue
        weighting. Company A grew 25% off a tiny base, company B grew 5.26%
        off a giant one; cap-weighting (60/40) prints 17.1% where the pooled
        truth (which is dominated by B's giant base, correctly) is 5.43%."""
        prior_total = sum(r["revenue_prev"] for r in self.COMPANIES)
        now_total = sum(r["revenue"] for r in self.COMPANIES)
        pooled_growth = (now_total - prior_total) / prior_total

        cap_total = sum(r["cap"] for r in self.COMPANIES)
        buggy_growth = sum(
            (r["cap"] / cap_total) * (r["revenue"] / r["revenue_prev"] - 1.0)
            for r in self.COMPANIES
        )
        self.assertAlmostEqual(buggy_growth, 0.171052631579, places=9)
        self.assertGreater(buggy_growth - pooled_growth, 0.10)


if __name__ == "__main__":
    unittest.main()
