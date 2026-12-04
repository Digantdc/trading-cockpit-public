"""Lane dec-governance (2026-10-26): owner decisions D-001, D-002, D-006, D-007.

D-001 policy 1.5 structural materiality discount (validate_card.materiality_discount, engine tiering),
D-002 T-001 review_as_model, D-006 M-029 split out of T-011, D-007 M-021 retired.
No network; reads the cards, policy.json and the two code modules only.

    python3 -m pytest -q tests/test_dec_governance.py
"""
import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]                     # sp500-dashboard
TV = ROOT.parent
MRM = TV / "model-risk-platform" / "pipeline"
sys.path.insert(0, str(MRM))
import validate_card as V                                       # noqa: E402

POLICY = json.load(open(MRM / "policy.json", encoding="utf-8"))


def card(mid):
    p = ROOT / "models" / mid / "MODEL_CARD.json"
    return json.load(open(p, encoding="utf-8"))


def tier(c):
    r = V.materiality_discount(c, POLICY)["rating"]
    return POLICY["tier_matrix"].get(f"{r}|{c['complexity']['rating']}")


def synth(**over):
    """A minimal structural High card that qualifies for the discount."""
    c = {"id": "M-999", "status": "production",
         "materiality": {"rating": "High", "human_reviewed": True},
         "complexity": {"rating": "Medium"},
         "classification": {"class": "model", "subtype": "structural", "fitted_parameters": "none",
                            "tests": {"estimates_unknown": True, "theory_assumptions": True,
                                      "decision_use": True, "fitted_to_data": False}}}
    for path, val in over.items():
        sec, key = path.split("__")
        if val is None:
            c[sec].pop(key, None)
        else:
            c[sec][key] = val
    return c


class PolicyShape(unittest.TestCase):
    def test_version_and_discount(self):
        self.assertEqual(POLICY["version"], "1.5")
        d = POLICY["materiality_discount"]
        self.assertEqual((d["from"], d["to"], d["id"]), ("High", "Medium", "structural_no_fit"))
        self.assertTrue(any(x.startswith("1.5 ") for x in POLICY["changelog"]))

    def test_policy_doc_carries_the_rule(self):
        doc = (TV / "model-risk-platform" / "docs" / "MODEL_TIERING_POLICY.md").read_text(encoding="utf-8")
        self.assertIn("Structural discount (v1.5", doc)
        self.assertIn("fitted_parameters", doc)


class DiscountRule(unittest.TestCase):
    def test_qualifying_card_drops_to_medium(self):
        r = V.materiality_discount(synth(), POLICY)
        self.assertEqual(r["rating"], "Medium")
        self.assertTrue(r["discount"]["applied"])
        self.assertFalse(r["agrees"])                            # card still says High -> warning
        msgs = [i["msg"] for i in V.validate_card(synth(), str(ROOT), POLICY) if i["path"] == "/materiality/rating"]
        self.assertTrue(msgs and "the tier uses 'Medium'" in msgs[0])

    def test_each_condition_is_required(self):
        for over in ({"classification__subtype": "ml"}, {"classification__subtype": "rule"},
                     {"classification__fitted_parameters": None}, {"classification__fitted_parameters": "fitted"},
                     {"materiality__human_reviewed": None}, {"materiality__human_reviewed": False}):
            r = V.materiality_discount(synth(**over), POLICY)
            self.assertEqual(r["rating"], "High", over)
            self.assertFalse(r["discount"]["applied"], over)

    def test_never_below_medium(self):
        r = V.materiality_discount(synth(materiality__rating="Medium"), POLICY)
        self.assertEqual(r["rating"], "Medium")
        r = V.materiality_discount(synth(materiality__rating="Low"), POLICY)
        self.assertEqual(r["rating"], "Low")

    def test_tool_needs_review_as_model(self):
        t = synth(classification__class="tool", classification__subtype="data")
        t["id"] = "T-999"
        self.assertEqual(V.materiality_discount(t, POLICY)["rating"], "High")
        t["classification"]["review_as_model"] = True
        self.assertEqual(V.materiality_discount(t, POLICY)["rating"], "Medium")

    def test_base_rating_drives_the_derivation(self):
        c = synth(materiality__rating="Medium", materiality__base_rating="High")
        r = V.materiality_discount(c, POLICY)
        self.assertEqual((r["rating"], r["agrees"]), ("Medium", True))
        c["materiality"]["human_reviewed"] = False                # an unearned discount is refused
        r = V.materiality_discount(c, POLICY)
        self.assertEqual((r["rating"], r["agrees"]), ("High", False))

    def test_bad_base_rating_is_an_error(self):
        c = synth(materiality__base_rating="Huge")
        errs = [i for i in V.validate_card(c, str(ROOT), POLICY) if i["severity"] == "error"]
        self.assertTrue(any(i["path"] == "/materiality/base_rating" for i in errs))

    def test_no_policy_discount_means_no_change(self):
        pol = copy.deepcopy(POLICY); pol.pop("materiality_discount")
        self.assertEqual(V.materiality_discount(synth(), pol)["rating"], "High")

    def test_untouched_card_is_not_engaged(self):
        r = V.materiality_discount(card("M-003"), POLICY)
        self.assertFalse(r["engaged"])
        self.assertEqual(r["rating"], card("M-003")["materiality"]["rating"])


class Decisions(unittest.TestCase):
    def test_d001_m002_tier_2(self):
        c = card("M-002")
        self.assertEqual((c["materiality"]["base_rating"], c["materiality"]["rating"]), ("High", "Medium"))
        self.assertEqual(c["classification"]["fitted_parameters"], "none")
        self.assertTrue(c["classification"]["frozen_choices"])
        self.assertEqual(tier(c), 2)
        self.assertEqual(c["frequency"]["revalidation"], "12m")
        self.assertEqual([i for i in V.validate_card(c, str(ROOT / "models" / "M-002"), POLICY)], [])

    def test_d002_t001_reviewed_as_model(self):
        c = card("T-001")
        self.assertIs(c["classification"]["review_as_model"], True)
        self.assertEqual(c["validation"]["status"], "reviewed")
        self.assertEqual(c["validation"]["date"], "2026-10-26")
        self.assertEqual(tier(c), 3)
        self.assertEqual([i for i in V.validate_card(c, str(ROOT / "models" / "T-001"), POLICY)], [])

    def test_d006_split(self):
        m, t = card("M-029"), card("T-011")
        self.assertEqual((t["classification"]["class"], t["classification"]["subtype"]), ("tool", "calculator"))
        self.assertEqual(t["classification"]["feeds"], ["M-029"])
        self.assertEqual((m["classification"]["class"], m["classification"]["subtype"]), ("model", "rule"))
        self.assertEqual(m["classification"]["override"]["class"], "model")
        self.assertTrue(m["validation"]["rating"].startswith("NOT VALIDATED"))
        self.assertEqual(tier(m), 4)
        errs = [i for i in V.validate_card(m, str(ROOT / "models" / "M-029"), POLICY) if i["severity"] == "error"]
        self.assertEqual(errs, [])
        ids = {json.load(open(p))["id"] for p in (ROOT / "models").glob("*/MODEL_CARD.json")}
        self.assertEqual(len([p for p in (ROOT / "models").glob("*/MODEL_CARD.json")]), len(ids))   # no id reused

    def test_d007_m021_retired(self):
        c = json.load(open(TV / "swing-odds-model" / "MODEL_CARD.json"))
        self.assertEqual(V.status_kind(c["status"]), "retired")
        self.assertEqual(c["retired"]["decision"], "D-007")
        self.assertFalse((Path.home() / "Library/LaunchAgents/com.digant.swingodds.daily.plist").exists())

    def test_d007_status_no_longer_expects_swo(self):
        spec = importlib.util.spec_from_file_location("ops_status_t", ROOT / "cockpit" / "ops_status.py")
        src = (ROOT / "cockpit" / "ops_status.py").read_text(encoding="utf-8")
        self.assertNotIn('("swo", "com.digant.swingodds.daily"', src)
        self.assertIsNotNone(spec)

    def test_d007_psi_monitor_skips_retired(self):
        sys.path.insert(0, str(ROOT / "pipeline"))
        import monitor_psi as M                                  # noqa: E402
        self.assertTrue(M.is_retired({"status": "retired 2026-10-26 (owner decision D-007)"}))
        self.assertFalse(M.is_retired({"status": "production"}))


if __name__ == "__main__":
    unittest.main()
