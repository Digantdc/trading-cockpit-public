"""tests/test_dossier_lane.py — the checks a 360° research lane passes before it ships (offline, hand-built fixtures).

    python3 -m pytest -q tests/test_dossier_lane.py

  missing rows   a lane row the merge dropped is reported (2026-11-30: 19 rows worth $1.2T were missing while --check,
                 the status string and the render test all passed); provenance and empty fields do not count
  bridges        a sub-total that its steps do not reach is reported; a bridge that ties is not
  audit          a cases set out of order, a decided gate in the future and a weak source host are reported
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import dossier_lane as Q  # noqa: E402

NEAR = {"dir": "by", "what": "Purchase commitments due within 12 months", "amount_usd": 213400, "src": "g1"}
LATER = {"dir": "by", "what": "Purchase commitments due later", "amount_usd": 711000, "src": "g1", "note": None}


def page(ledger):
    return {"lenses": {"L07": {"res": {"ledger": [dict(x, _m="lane:D03", src=["D03:g1"]) for x in ledger]}}}}


class MissingRows(unittest.TestCase):
    REC = {"lenses": {"L07": {"read": "…", "src": ["g1"], "ledger": [NEAR, LATER]}}}

    def test_a_dropped_sibling_row_is_reported(self):
        gone = list(Q.missing_rows(self.REC, page([NEAR])))
        self.assertEqual([(lens, k, x["what"]) for lens, k, x in gone],
                         [("L07", "ledger", "Purchase commitments due later")])

    def test_provenance_and_empty_fields_do_not_count(self):
        self.assertEqual(list(Q.missing_rows(self.REC, page([NEAR, {k: v for k, v in LATER.items() if v}]))), [])

    def test_a_company_without_the_lens_loses_every_row(self):
        self.assertEqual(len(list(Q.missing_rows(self.REC, {"lenses": {}}))), 2)


class Bridge(unittest.TestCase):
    def test_a_jump_from_profit_to_cash_is_reported(self):
        self.assertTrue(Q.bridge([{"step": "Net income", "v": 100}, {"step": "Operating cash flow", "v": 60}], "L05"))

    def test_a_bridge_that_ties_passes(self):
        self.assertEqual(Q.bridge([{"step": "Net income", "v": 100}, {"step": "+ D&A", "v": 30},
                                   {"step": "− Working capital", "v": -70}, {"step": "Operating cash flow", "v": 60},
                                   {"step": "− Capex", "v": -20}, {"step": "FCF", "v": 40}], "L05"), [])


class Audit(unittest.TestCase):
    def test_order_dates_and_hosts(self):
        case = {"ebit_margin_2027": 10, "drivers": [1, 2, 3], "must_be_true": ["a", "b", "c"], "note": "n"}
        cases = {k: dict(case, rev_2027=r, fcf_2027=f) for k, r, f in (("bear", 90, 5), ("base", 80, 4), ("bull", 70, 3))}
        out = "\n".join(Q.audit_company({
            "sources": [{"id": "s1", "url": "https://finance.yahoo.com/x", "date": "2026-01"}],
            "lenses": {"L08": {"gates": [{"date": "2999-01-01", "status": "pass", "what": "ship", "src": "s1"}]},
                       "L10": {"cases": cases}}}))
        for needle in ("rev_2027 does not rise", "fcf_2027 does not rise", "gate 2999-01-01 is 'pass'", "weak host"):
            self.assertIn(needle, out)


if __name__ == "__main__":
    unittest.main()
