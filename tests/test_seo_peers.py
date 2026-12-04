"""pipeline/seo_pages.py pick_peers: named rivals lead for the companies a sector landscape covers (2026-11-30).

Made-up companies, so each expected list can be worked out by hand. The rule is the app's (company.js cvPickPeers): named rivals
first, then the old set fills the places left up to six. A company with no rivals keeps the set it had."""
import sys
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import seo_pages as SP  # noqa: E402


def co(sym, mcap=1e9, nk=None, **kw):
    return {"sym": sym, "mcap": mcap, "nk": nk or sym.lower(), "dup": False, "name": sym, "short": sym, "sec": "Tech",
            "ind": "Software", "region": "United States", "route": "dcf", **kw}


class Data:
    """Only what pick_peers reads: ten software companies near the subject in size, plus whatever a test adds."""

    def __init__(self, extra=(), riv=None):
        rows = [co("SUB")] + [co(f"SW{i}", 1e9 * (1 + i / 10)) for i in range(10)] + list(extra)
        self.by = {r["sym"]: r for r in rows}
        self.kept_of, self.rho = {}, {}
        self.g_ind, self.g_secm, self.g_route = defaultdict(list), defaultdict(list), defaultdict(list)
        for r in rows:
            self.g_ind[(r["sec"], r["ind"])].append(r)
            self.g_secm[(r["sec"], r["region"])].append(r)
            self.g_route[r["route"]].append(r)
        if riv is not None:
            self.riv = riv


def miner(sym, mcap=9e9, **kw):
    return co(sym, mcap, ind="Data centres", route="lease", **kw)


def peers(d, sym="SUB"):
    p = SP.pick_peers(d, d.by[sym])
    return p["cut"], [r["sym"] for r in p["rows"]], p["why"]


class NamedRivals(unittest.TestCase):
    def test_six_or_more_rivals_are_the_whole_set_in_their_own_order(self):
        names = [f"R{i}" for i in range(7)]
        d = Data([miner(n, mcap=1e9 * 10 ** i) for i, n in enumerate(names)], {"SUB": names})       # far outside any size band
        cut, got, why = peers(d)
        self.assertEqual((cut, got), ("riv", names))
        self.assertNotIn("The last", why)

    def test_a_short_list_is_filled_up_to_six_from_the_old_set(self):
        d = Data([miner("R1"), miner("R2")], {"SUB": ["R2", "R1"]})
        cut, got, why = peers(d)
        self.assertEqual((cut, got), ("riv", ["R2", "R1", "SW0", "SW1", "SW2", "SW3"]))
        self.assertIn("The last 4 are from the next set, to make 6: industry:", why)
        d = Data([miner(f"R{i}") for i in range(5)], {"SUB": [f"R{i}" for i in range(5)]})
        self.assertIn("The last one is from the next set, to make 6", peers(d)[2])

    def test_a_rival_already_in_the_old_set_is_listed_once(self):
        self.assertEqual(peers(Data([miner("R1")], {"SUB": ["SW1", "R1"]}))[1], ["SW1", "R1", "SW0", "SW2", "SW3", "SW4"])

    def test_itself_duplicates_other_share_classes_and_unknown_symbols_are_left_out(self):
        extra = [miner("R1", nk="alpha"), miner("R1B", nk="alpha"), miner("DUP", dup=True), miner("SELF2", nk="sub")]
        d = Data(extra, {"SUB": ["SUB", "R1", "R1B", "DUP", "SELF2", "NOPE"]})
        self.assertEqual(peers(d)[1], ["R1", "SW0", "SW1", "SW2", "SW3", "SW4"])

    def test_a_filler_is_never_another_share_class_of_a_rival(self):
        d = Data([miner("R1", nk="sw0")], {"SUB": ["R1"]})
        self.assertEqual(peers(d)[1], ["R1", "SW1", "SW2", "SW3", "SW4", "SW5"])

    def test_at_most_twenty(self):
        names = [f"R{i}" for i in range(30)]
        self.assertEqual(peers(Data([miner(n) for n in names], {"SUB": names}))[1], names[:20])

    def test_no_usable_rivals_means_no_change(self):
        want = peers(Data())                                            # data loaded before rivals existed: no `riv` at all
        self.assertEqual(want[0], "ind")
        for riv in ({}, {"SUB": []}, {"SUB": ["NOPE", "SUB"]}, {"OTHER": ["SW1"]}):
            with self.subTest(str(riv)):
                self.assertEqual(peers(Data(riv=riv)), want)

    def test_every_set_has_a_label(self):
        self.assertTrue(SP.CUT_LABEL["riv"].startswith("Competitors:"))


if __name__ == "__main__":
    unittest.main()
