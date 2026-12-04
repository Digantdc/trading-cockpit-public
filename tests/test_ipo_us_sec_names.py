"""ipo_us_sec_names.classify — merged SPACs found from EDGAR former names (no network)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import ipo_us_sec_names as m  # noqa: E402


def sub(former, sic=""):
    return {"formerNames": [{"name": n} for n in former], "sic": sic}


class Classify(unittest.TestCase):
    TEN = {"issue_price": 10.0}

    def test_spac_former_name_flags_a_renamed_row(self):
        v = m.classify(self.TEN, sub(["HealthCor Catalio Acquisition Corp."], "3845"))      # HCAQ = Hyperfine
        self.assertTrue(v["spac"])
        self.assertIn("former name", v["why"])

    def test_spac_shaped_names_the_ipo_name_test_misses(self):
        for n in ("Novus Capital Corp II", "FS Development Corp. II", "SVF Investment Corp. 3",
                  "Dynamics Special Purpose Corp.", "Social Capital Suvretta Holdings Corp. III", "GigCapital5, Inc.",
                  "Perceptive Capital Solutions Corp"):
            self.assertTrue(m.classify(self.TEN, sub([n]))["spac"], n)

    def test_blank_check_sic_flags_an_unmerged_spac(self):
        self.assertTrue(m.classify(self.TEN, sub([], "6770"))["spac"])

    def test_real_ten_dollar_ipos_stay_ipos(self):
        for n in ("AeroClean Technologies, Inc.", "Agrify Corp", "Healthy Choice Wellness Corp.", "Hywin Holdings Ltd.",
                  "LONGEVERON LLC", "Incysus Therapeutics, Inc."):
            self.assertFalse(m.classify(self.TEN, sub([n], "2836"))["spac"], n)

    def test_only_ten_dollar_offers_are_judged(self):
        self.assertFalse(m.classify({"issue_price": 18.0}, sub(["Rotor Acquisition Corp."], "6770"))["spac"])
        self.assertFalse(m.classify({"issue_price": None}, sub([], "6770"))["spac"])


if __name__ == "__main__":
    unittest.main()
