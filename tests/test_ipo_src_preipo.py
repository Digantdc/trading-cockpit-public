"""pipeline/ipo_src_preipo.py on saved Hyperliquid / Polymarket / Kalshi replies
(tests/fixtures/ipo/pre_*.json, fetched 2026-10-13 and trimmed). No network: fetch() is driven
through a fake Http that serves the fixtures. Covers the dex scan, unit assignment, the quality
letter, delisted / zero-volume / listed drops, Polymarket outcomePrices parsing and its dead-book
guards, ladder thinning, bracket-set choice, the Kalshi mid, seed matching, the failure policy,
history, and the spec-§5 shape (market-implied only — no post-listing price, no valuation opinion)."""
import copy
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic        # noqa: E402
import ipo_src_preipo as pre   # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo"
TODAY = "2026-10-13"
ASOF = "2026-10-13T14:58:20+08:00"


def text(name: str) -> str:
    return (FIX / name).read_text("utf-8")


def load(name: str):
    return json.loads(text(name))


BODY = {"hl:perpDexs": text("pre_hl_perpDexs.json"), "hl:io": text("pre_hl_meta_io.json"),
        "hl:xyz": text("pre_hl_meta_xyz.json"), "hl:para": text("pre_hl_meta_para.json"),
        "pm": text("pre_pm_events.json")}
for _t in ("KXIPOANTHROPIC", "KXIPOOPENAI", "KXIPOOURA", "KXSTRIPEIPO"):
    BODY[f"kalshi:{_t}"] = text(f"pre_kalshi_{_t}.json")

VENUE_KEYS = {"venue", "coin", "unit", "value", "oracle", "oi_usd", "vol24_usd", "funding_1h",
              "asof", "quality", "url"}
ODDS_KEYS = {"venue", "question", "prob", "vol_usd", "end", "rule", "url"}
ENTRY_KEYS = {"company", "anchor", "venues", "odds", "brackets"}
ANCHOR_KEYS = {"round_date", "round_val_usd_bn", "filed_status"}


class FakeHttp:
    """Serves the fixtures. fail = {key: http_status | "raise"}; a key without a fixture is a 404.
    Keys: hl:perpDexs, hl:<dex>, pm, kalshi:<SERIES>."""

    def __init__(self, fail=None, body=None, offline=False):
        self.fail = fail or {}
        self.body = body or {}
        self.offline = offline
        self.n_requests = 0
        self.calls = []

    def _reply(self, key, url):
        self.n_requests += 1
        self.calls.append(key)
        f = self.fail.get(key)
        if f == "raise":
            raise ic.IpoFetchError(f"down: {key}")
        if f:
            return ic.Resp(f, b"error", url)
        body = self.body.get(key, BODY.get(key))
        if body is None:
            return ic.Resp(404, b"not found", url)
        return ic.Resp(200, body.encode("utf-8"), url, fetched_at=ASOF)

    def post_json(self, url, body, headers=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        assert url == pre.HL_URL
        return self._reply("hl:perpDexs" if body.get("type") == "perpDexs" else f"hl:{body.get('dex')}", url)

    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None):
        if url == pre.PM_URL:
            return self._reply("pm", url)
        assert url == pre.KALSHI_URL
        return self._reply(f"kalshi:{(params or {}).get('series_ticker')}", url)


def meta(name):
    return load(f"pre_hl_meta_{name}.json")


def patched(payload, coin, universe=None, ctx=None):
    """A deep copy of a metaAndAssetCtxs payload with one coin's universe / context keys changed."""
    p = copy.deepcopy(payload)
    i = next(i for i, u in enumerate(p[0]["universe"]) if u["name"] == coin)
    p[0]["universe"][i].update(universe or {})
    for k, v in list(p[0]["universe"][i].items()):
        if v is None:
            del p[0]["universe"][i][k]
    p[1][i].update(ctx or {})
    return p


def pm_market(prob="0.5", **kw):
    m = {"question": "Q?", "groupItemTitle": "x", "outcomes": '["Yes", "No"]',
         "outcomePrices": json.dumps([str(prob), str(round(1 - float(prob), 4))]), "volumeNum": 1000.0,
         "endDate": "2027-01-01T04:59:00Z", "closed": False, "active": True, "bestBid": float(prob) - 0.01,
         "bestAsk": float(prob) + 0.01}
    m.update(kw)
    return m


class TestSeedMatching(unittest.TestCase):
    def test_coin_exact_then_name_on_any_dex(self):
        self.assertEqual(pre.seed_for_coin("io:ANTH")["company"], "Anthropic")
        self.assertEqual(pre.seed_for_coin("xyz:OAI")["company"], "OpenAI")
        self.assertEqual(pre.seed_for_coin("xyz:OURA")["company"], "Oura")
        self.assertEqual(pre.seed_for_coin("para:ANTH")["company"], "Anthropic")       # name on another dex
        self.assertEqual(pre.seed_for_coin("vntl:OPENAI")["company"], "OpenAI")        # alias
        self.assertTrue(pre.seed_for_coin("xyz:SPCX")["listed"])
        self.assertTrue(pre.seed_for_coin("xyz:CBRS")["listed"])

    def test_coin_misses(self):
        for coin in ("io:SNDK", "xyz:SHEIN", "para:UNITREE", "", None, "ANTHRO"):
            self.assertIsNone(pre.seed_for_coin(coin), coin)

    def test_slug_prefixes(self):
        hit = {"anthropic-ipo-by": "Anthropic", "anthropic-ipo-closing-market-cap-979": "Anthropic",
               "what-will-anthropics-ipo-valuation-be": "Anthropic", "openai-ipo-by": "OpenAI",
               "what-will-openais-ipo-valuation-be": "OpenAI", "oura-ipo-closing-market-cap": "Oura",
               "discord-ipo-by-20260626190538045": "Discord",
               "stripe-ipo-closing-market-cap-20260630151339099": "Stripe"}
        for slug, company in hit.items():
            self.assertEqual(pre.seed_for_slug(slug)["company"], company, slug)
        for slug in ("in-which-month-will-anthropic-ipo", "openai-1t-ipo-before-2027",
                     "deepseek-ipo-byptptpt-20260714175933543", "will-anthropic-or-openai-ipo-first",
                     "what-will-anthropics-public-ticker-be", "", None):
            self.assertIsNone(pre.seed_for_slug(slug), slug)

    def test_seed_table_shape(self):
        names = [s["company"] for s in pre.SEEDS]
        self.assertEqual(len(names), len(set(names)))
        for s in pre.SEEDS:
            if s.get("listed"):
                self.assertFalse(s.get("pm") or s.get("kalshi"), s["company"])
            for coin in s.get("hl", ()):
                self.assertIn(":", coin)
        self.assertEqual(pre._anchor(pre.SEEDS[0]),
                         {"round_date": "2026-05-28", "round_val_usd_bn": 965.0, "filed_status": "private"})
        self.assertEqual(pre._anchor(pre.seed_for_coin("xyz:OURA"))["filed_status"], "s1")


class TestDexScan(unittest.TestCase):
    def test_live_dex_list(self):
        stats = {}
        self.assertEqual(pre.hl_dexes_to_scan(load("pre_hl_perpDexs.json"), stats=stats), ["io", "xyz", "para"])
        self.assertEqual(stats, {})

    def test_sunset_dex_is_not_scanned(self):
        dexs = load("pre_hl_perpDexs.json")
        vntl = next(d for d in dexs if d and d["name"] == "vntl")
        self.assertIn("vntl:ANTHROPIC", [a[0] for a in vntl["assetToStreamingOiCap"]])
        self.assertNotIn("vntl", pre.hl_dexes_to_scan(dexs))

    def test_no_dex_list_falls_back_to_the_defaults(self):
        self.assertEqual(pre.hl_dexes_to_scan(None), ["io", "xyz"])
        self.assertEqual(pre.hl_dexes_to_scan([None, "junk", {}]), ["io", "xyz"])

    def test_removed_default_dex_and_extra_cap(self):
        dexs = [None, {"name": "xyz", "assetToStreamingOiCap": [["xyz:OURA", "1"]]}]
        dexs += [{"name": n, "assetToStreamingOiCap": [[f"{n}:OAI", "1"]]} for n in ("aa", "bb", "cc")]
        dexs.append({"name": "eq", "assetToStreamingOiCap": [["eq:SPCX", "1"], ["eq:TSLA", "1"]]})
        stats = {}
        self.assertEqual(pre.hl_dexes_to_scan(dexs, stats=stats), ["xyz", "aa", "bb"])   # io gone; cap 2
        self.assertEqual(stats, {"hl_dex_not_scanned": ["cc"]})                          # eq: listed coin only


class TestHyperliquidParse(unittest.TestCase):
    def test_io_valuation_perps(self):
        stats = {}
        got = dict(pre.parse_hl_meta(meta("io"), "io", ASOF, stats=stats))
        self.assertEqual(sorted(got), ["Anthropic", "OpenAI"])                 # SNDK, NBIS, … are not seeds
        a = got["Anthropic"]
        self.assertEqual(set(a), VENUE_KEYS)
        self.assertEqual((a["venue"], a["coin"], a["unit"]), ("HL-io", "io:ANTH", "val_usd_bn"))
        self.assertEqual((a["value"], a["oracle"]), (2047.9, 2045.9))
        self.assertAlmostEqual(a["oi_usd"], 20670.618 * 2047.9, places=1)      # contracts × mark
        self.assertEqual(a["vol24_usd"], 10736329.43)
        self.assertAlmostEqual(a["funding_1h"], 0.0000141895)
        self.assertEqual((a["asof"], a["quality"]), (ASOF, "A"))               # $42.3M open interest
        self.assertEqual(a["url"], "https://app.hyperliquid.xyz/trade/io:ANTH")
        self.assertEqual((got["OpenAI"]["value"], got["OpenAI"]["quality"]), (1680.6, "B"))   # $5.46M
        self.assertEqual(stats, {})

    def test_xyz_per_share_and_listed_skip(self):
        stats = {}
        got = pre.parse_hl_meta(meta("xyz"), "xyz", ASOF, stats=stats)
        self.assertEqual([c for c, _ in got], ["Oura"])
        v = got[0][1]
        self.assertEqual((v["venue"], v["coin"], v["unit"], v["value"]), ("HL-xyz", "xyz:OURA", "per_share", 48.394))
        self.assertEqual(v["quality"], "D")                                    # $0.79M open interest
        self.assertEqual(sorted(stats["hl_skipped_listed"]), ["xyz:CBRS", "xyz:SPCX"])

    def test_delisted_seed_coin_is_dropped(self):
        stats = {}
        self.assertEqual(pre.parse_hl_meta(meta("para"), "para", ASOF, stats=stats), [])
        self.assertEqual(stats, {"hl_delisted": ["para:ANTH"]})
        stats = {}
        got = pre.parse_hl_meta(patched(meta("io"), "io:ANTH", universe={"isDelisted": True}), "io", ASOF, stats=stats)
        self.assertEqual([c for c, _ in got], ["OpenAI"])
        self.assertEqual(stats, {"hl_delisted": ["io:ANTH"]})

    def test_zero_volume_is_dropped(self):
        for dead in ("0.0", "0", None, ""):
            stats = {}
            got = pre.parse_hl_meta(patched(meta("io"), "io:OAI", ctx={"dayNtlVlm": dead}), "io", ASOF, stats=stats)
            self.assertEqual([c for c, _ in got], ["Anthropic"], dead)
            self.assertEqual(stats, {"hl_zero_volume": ["io:OAI"]})

    def test_live_coin_on_an_unmapped_dex_is_reported_not_published(self):
        live = patched(meta("para"), "para:ANTH", universe={"isDelisted": None},
                       ctx={"dayNtlVlm": "50000.0", "openInterest": "100.0"})
        stats = {}
        self.assertEqual(pre.parse_hl_meta(live, "para", ASOF, stats=stats), [])
        self.assertEqual(stats, {"hl_unit_unmapped": ["para:ANTH"]})
        self.assertNotIn("para", pre.HL_DEX_UNIT)
        self.assertEqual(pre.HL_DEX_UNIT["io"], "val_usd_bn")
        self.assertEqual(pre.HL_DEX_UNIT["vntl"], "val_usd_bn")
        self.assertEqual(pre.HL_DEX_UNIT["xyz"], "per_share")

    def test_quality_letter(self):
        cases = [(20e6, "A"), (42.3e6, "A"), (19_999_999, "B"), (5e6, "B"), (4_999_999, "C"), (1e6, "C"),
                 (999_999, "D"), (0, "D"), (None, "D")]
        for oi, letter in cases:
            self.assertEqual(pre.quality_letter(oi), letter, oi)
        self.assertEqual(pre.quality_letter(50e6, 2000.0, 1960.0), "A")        # 2.0% from the oracle
        self.assertEqual(pre.quality_letter(50e6, 2277.0, 1254.0), "D")        # the 2026-05-28 failure shape
        self.assertEqual(pre.quality_letter(50e6, 100.0, 106.0), "D")          # 5.7% below

    def test_oracle_gap_forces_d(self):
        stats = {}
        got = dict(pre.parse_hl_meta(patched(meta("io"), "io:ANTH", ctx={"oraclePx": "1800.0"}), "io", ASOF, stats=stats))
        self.assertEqual(got["Anthropic"]["quality"], "D")
        self.assertEqual(got["Anthropic"]["oracle"], 1800.0)
        self.assertEqual(stats, {"hl_oracle_gap": ["io:ANTH"]})

    def test_malformed_never_raises(self):
        for bad in (None, {}, [], [{}], "x", [{"universe": "x"}, []], [{"universe": []}], 7):
            stats = {}
            self.assertEqual(pre.parse_hl_meta(bad, "io", ASOF, stats=stats), [])
        rows = [{"universe": [{"name": "io:ANTH"}, "junk", {"name": "io:OAI"}, {}],
                 "collateralToken": 0},
                [{"markPx": "abc", "dayNtlVlm": "5"}, {}, {"markPx": "10", "dayNtlVlm": "5"}, {}]]
        stats = {}
        got = pre.parse_hl_meta(rows, "io", ASOF, stats=stats)
        self.assertEqual([(c, v["value"], v["oi_usd"], v["quality"]) for c, v in got], [("OpenAI", 10.0, None, "D")])
        self.assertEqual(stats["hl_malformed"], 3)


class TestPolymarketProb(unittest.TestCase):
    def test_outcome_prices_json_strings(self):
        self.assertEqual(pre.pm_yes_prob(pm_market(outcomePrices='["0.695", "0.305"]', bestBid=0.69, bestAsk=0.7)),
                         (0.695, None))
        self.assertEqual(pre.pm_yes_prob(pm_market(outcomes='["No", "Yes"]', outcomePrices='["0.3", "0.7"]',
                                                   bestBid=None, bestAsk=None)), (0.7, None))
        self.assertEqual(pre.pm_yes_prob(pm_market(outcomes=["Yes", "No"], outcomePrices=[0.25, 0.75],
                                                   bestBid=0.24, bestAsk=0.26)), (0.25, None))
        self.assertEqual(pre.pm_yes_prob(pm_market(outcomePrices='["0.0005", "0.9995"]', bestBid=None,
                                                   bestAsk=0.001)), (0.0005, None))

    def test_malformed(self):
        for kw in ({"outcomePrices": "not json"}, {"outcomePrices": '{"a": 1}'}, {"outcomePrices": '["0.5"]'},
                   {"outcomes": '["Up", "Down"]'}, {"outcomePrices": '["1.7", "-0.7"]'},
                   {"outcomePrices": '["abc", "0.5"]'}, {"outcomes": None}):
            self.assertEqual(pre.pm_yes_prob(pm_market(**kw)), (None, "malformed"), kw)
        self.assertEqual(pre.pm_yes_prob(None), (None, "malformed"))
        self.assertEqual(pre.pm_yes_prob("x"), (None, "malformed"))

    def test_dead_books_are_not_probabilities(self):
        self.assertEqual(pre.pm_yes_prob(pm_market(closed=True)), (None, "closed"))
        self.assertEqual(pre.pm_yes_prob(pm_market(active=False)), (None, "inactive"))
        self.assertEqual(pre.pm_yes_prob(pm_market(volumeNum=0)), (None, "untraded"))
        self.assertEqual(pre.pm_yes_prob(pm_market(volumeNum=None)), (None, "untraded"))
        # Stripe "<$150B" on 2026-10-13: bid 0.03 / ask 0.81 -> the 0.42 "price" is an empty-book midpoint
        self.assertEqual(pre.pm_yes_prob(pm_market("0.42", bestBid=0.03, bestAsk=0.81, volumeNum=50)), (None, "wide"))
        self.assertEqual(pre.pm_yes_prob(pm_market("0.068", bestBid=0.017, bestAsk=0.119)), (0.068, None))

    def test_event_kinds(self):
        kinds = {"Anthropic IPO by __?": "ladder", "OpenAI IPO by...?": "ladder",
                 "Anthropic IPO Closing Market Cap": "close_cap",
                 "Anthropic IPO Closing Market Cap (Middle Brackets)": "close_cap",
                 "Anthropic IPO closing market cap above ___ ?": None,
                 "Anthropic or OpenAI: higher IPO closing market cap?": None,
                 "What will Anthropic's IPO valuation be?": "ipo_val",
                 "Largest IPO by market cap in 2026?": "largest",
                 "In which month will Anthropic IPO?": None, "Lead Bank in Anthropic's IPO?": None}
        for title, kind in kinds.items():
            self.assertEqual(pre.pm_event_kind({"title": title, "slug": "s"}), kind, title)

    def test_bracket_labels(self):
        pairs = {"$1.25–$1.5T": "1.25–1.5T", "<$1.25T": "<1.25T", "$3.0T+": "3.0T+", "$150B-$200B": "150B–200B",
                 "750B–1T": "750B–1T", "$10B–$12.5B": "10B–12.5B", "5–8B": "5–8B", "<500B": "<500B"}
        for raw, label in pairs.items():
            self.assertEqual(pre.bracket_label(raw), label)


class TestPolymarketEvents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = load("pre_pm_events.json")
        cls.stats = {}
        cls.pm = pre.parse_pm_events(cls.events, stats=cls.stats)

    def test_ipo_by_ladder(self):
        rows = self.pm["odds"]["Anthropic"]
        self.assertEqual([r["prob"] for r in rows], [0.0615, 0.525, 0.645, 0.695])      # Oct rungs < 1% dropped
        self.assertEqual([r["end"] for r in rows], ["2026-11-15", "2026-11-30", "2026-12-15", "2026-12-31"])
        last = rows[-1]
        self.assertEqual(set(last), ODDS_KEYS)
        self.assertEqual(last["question"], "Will Anthropic IPO by December 31, 2026?")
        self.assertEqual((last["venue"], last["rule"]), ("PM", "first trade"))
        self.assertEqual(last["vol_usd"], 1088009.44)
        self.assertEqual(last["url"], "https://polymarket.com/event/anthropic-ipo-by")
        self.assertEqual([(r["end"], r["prob"]) for r in self.pm["odds"]["OpenAI"]],
                         [("2026-12-31", 0.0435), ("2027-03-31", 0.205), ("2027-06-30", 0.365)])   # 5 closed rungs gone
        self.assertEqual([r["prob"] for r in self.pm["odds"]["Discord"]], [0.0215, 0.0325, 0.06])
        self.assertNotIn("Oura", self.pm["odds"])                                       # no "IPO by" event

    def test_bracket_set_choice(self):
        chosen = self.stats["pm_bracket_event"]
        self.assertEqual(chosen["Anthropic"], "anthropic-ipo-closing-market-cap-higher-strikes")   # peak 0.27, not 0.76 / 0.94
        self.assertEqual(chosen["OpenAI"], "openai-ipo-closing-market-cap-554")                    # not the 95%-no-IPO set
        b = self.pm["brackets"]["Anthropic"]
        self.assertEqual([x["label"] for x in b], ["<1.25T", "1.25–1.5T", "1.5–1.75T", "1.75–2.0T", "2.0–2.25T",
                                                   "2.25–2.5T", "2.5–2.75T", "2.75–3.0T", "3.0T+"])
        self.assertEqual([x["prob"] for x in b], [0.021, 0.0345, 0.091, 0.245, 0.2695, 0.215, 0.0985, 0.0175, 0.0295])
        for company, rows in self.pm["brackets"].items():
            self.assertTrue(all(set(x) == {"label", "prob"} for x in rows), company)
            self.assertFalse(any("ipo" in x["label"].lower() for x in rows), company)   # caps only
        self.assertEqual(len(self.pm["brackets"]["Oura"]), 7)
        self.assertEqual(self.pm["brackets"]["Discord"][3], {"label": "11–14B", "prob": 0.103})

    def test_dead_bracket_sets_are_rejected(self):
        self.assertNotIn("Stripe", self.pm["brackets"])
        self.assertNotIn("Databricks", self.pm["brackets"])
        rejected = self.stats["pm_sets_rejected"]
        self.assertEqual(rejected["stripe-ipo-closing-market-cap-20260630151339099"], "incomplete (wide)")
        self.assertEqual(rejected["databricks-ipo-closing-market-cap-20260630152322605"], "incomplete (wide)")

    def test_offer_valuation_rows_pay_on_pricing(self):
        extra = self.pm["extra"]["Anthropic"]
        self.assertEqual([(r["rule"], r["prob"]) for r in extra], [("pricing", 0.37), ("pricing", 0.359)])
        self.assertEqual(extra[0]["question"], "Will Anthropic's IPO valuation be between $1.75T and $2.00T?")
        self.assertEqual(extra[0]["url"], "https://polymarket.com/event/what-will-anthropics-ipo-valuation-be")
        self.assertEqual(extra[0]["end"], "2027-12-31")
        for rows in list(self.pm["odds"].values()) + list(self.pm["extra"].values()):
            self.assertTrue(all(set(r) == ODDS_KEYS for r in rows))
            self.assertTrue(all(r["rule"] in ("first trade", "pricing") for r in rows))   # "ipo price" until v1.1

    def test_not_ipo_markets_never_reach_the_odds(self):
        """v1.1: "Will X not IPO by <date>?" (the bracket sets' "No IPO" bucket) used to be an odds row
        with rule "first trade" — in the "IPO by" ladder its bar showed the chance of NOT listing."""
        every = [r for rows in list(self.pm["odds"].values()) + list(self.pm["extra"].values()) for r in rows]
        self.assertTrue(every)
        self.assertFalse([r["question"] for r in every if pre.pm_negated(r["question"])])
        self.assertFalse([r["question"] for r in every if " not " in r["question"].lower()])
        # the four sets that are used each had one: Anthropic 2.6%, OpenAI, Oura 88.9%, Discord 61.5%
        self.assertEqual(self.stats["pm_not_ipo_dropped"], 4)
        self.assertNotIn("Oura", self.pm["extra"])                  # its only extra row was the no-IPO bucket
        self.assertNotIn("Discord", self.pm["extra"])
        # the histograms are untouched: caps only, as before
        self.assertEqual(len(self.pm["brackets"]["Oura"]), 7)
        self.assertEqual(len(self.pm["brackets"]["Anthropic"]), 9)

    def test_negated_rung_inside_an_ipo_by_ladder_is_dropped(self):
        mk = lambda q, yes, title: {"question": q, "groupItemTitle": title, "outcomes": '["Yes", "No"]',   # noqa: E731
                                    "outcomePrices": json.dumps([str(yes), str(round(1 - yes, 3))]), "active": True,
                                    "closed": False, "bestBid": yes - 0.01, "bestAsk": yes + 0.01, "volumeNum": 9000,
                                    "endDate": "2026-12-31T23:59:00Z"}
        ev = {"slug": "anthropic-ipo-by", "title": "Anthropic IPO by ...?", "endDate": "2026-12-31T23:59:00Z",
              "markets": [mk("Will Anthropic IPO by December 31, 2026?", 0.70, "December 31"),
                          mk("Will Anthropic not IPO by December 31, 2026?", 0.30, "No IPO by December 31")]}
        stats = {}
        pm = pre.parse_pm_events([ev], stats=stats)
        self.assertEqual([(r["question"], r["prob"]) for r in pm["odds"]["Anthropic"]],
                         [("Will Anthropic IPO by December 31, 2026?", 0.7)])
        self.assertEqual(stats["pm_not_ipo_dropped"], 1)

    def test_pm_negated_wording(self):
        for q in ("Will Anthropic not IPO by December 31, 2027?", "Will Oura not IPO before January 2027?",
                  "No IPO by December 31, 2027", "OpenAI will never IPO", "Stripe won't IPO in 2026",
                  "Stripe won\u2019t IPO in 2026", "Will Discord not have an IPO by June?"):
            self.assertTrue(pre.pm_negated(q), q)
        for q in ("Will Anthropic IPO by November 15, 2026?", "Will Anthropic's IPO valuation be between $1.75T and $2.00T?",
                  "Will SpaceX have the highest IPO Market Cap 2026?", "Notion IPO by June?", "", None):
            self.assertFalse(pre.pm_negated(q), q)
        self.assertTrue(pre.pm_negated("December 31", "No IPO by December 31"))     # any of the texts
        # verification pass: wordings the first filter did not know, and ones it must leave alone
        for q in ("Will Stripe remain private through 2026?", "Will Databricks still be private on Jan 1?",
                  "Will Stripe fail to IPO in 2026?", "Anthropic does not confirm an IPO before Jan 1, 2027?",
                  "Will Shein not go public in 2026?", "Will X not list on a US exchange by June?",
                  "Will X IPO not happen before 2027?"):
            self.assertTrue(pre.pm_negated(q), q)
        for q in ("Anthropic confirms an IPO before Nov 1, 2026?", "Will OpenAI's IPO valuation be less than $1T?",
                  "X begins trading on a US exchange before Jan 1, 2027?", "Will Stripe IPO if not acquired first?",
                  "Largest IPO by market cap in 2026?", "Will a private company list in 2026?"):
            self.assertFalse(pre.pm_negated(q), q)

    def test_no_venue_and_no_list_keeps_a_not_ipo_row(self):
        """The ladder filter is Polymarket's; Kalshi rows, the topic entry and the last assembly step
        leave a "will NOT IPO" market out as well."""
        km = {"status": "active", "result": "", "yes_bid_dollars": "0.3000", "yes_ask_dollars": "0.3400",
              "volume_fp": "1000", "notional_value_dollars": "1", "close_time": "2027-01-01T04:59:00Z"}
        payload = {"markets": [
            dict(km, title="Will Stripe IPO?", yes_sub_title="Before Jan 1, 2027",
                 rules_primary="If Stripe confirms an IPO before Jan 1, 2027, then the market resolves to Yes."),
            dict(km, title="Will Stripe not IPO?", yes_sub_title="Before Jan 1, 2027",
                 rules_primary="If Stripe does not confirm an IPO before Jan 1, 2027, then the market resolves to Yes.")]}
        stats = {}
        rows = pre.parse_kalshi_markets(payload, "KXSTRIPEIPO", stats)
        self.assertEqual([r["question"] for r in rows], ["Stripe confirms an IPO before Jan 1, 2027?"])
        self.assertEqual(stats["kalshi_not_ipo_dropped"], 1)
        # the topic: a negated line is dropped, the rest keep the topic's own rule
        mk = lambda q, yes, title: {"question": q, "groupItemTitle": title, "outcomes": '["Yes", "No"]',   # noqa: E731
                                    "outcomePrices": json.dumps([str(yes), str(round(1 - yes, 3))]), "active": True,
                                    "closed": False, "bestBid": yes - 0.01, "bestAsk": yes + 0.01, "volumeNum": 9000,
                                    "endDate": "2027-01-01T00:00:00Z"}
        ev = {"slug": "largest-ipo-by-market-cap-in-2026-287", "title": "Largest IPO by market cap in 2026?",
              "markets": [mk("Will Anthropic have the highest IPO Market Cap 2026?", 0.52, "Anthropic"),
                          mk("Will there be no IPO above $100B in 2026?", 0.05, "No IPO above $100B")]}
        stats = {}
        big = pre.parse_pm_events([ev], stats=stats)["largest"]
        self.assertEqual([(o["question"], o["rule"]) for o in big["odds"]],
                         [("Will Anthropic have the highest IPO Market Cap 2026?", pre.RULE_LARGEST)])
        self.assertEqual(stats["pm_not_ipo_dropped"], 1)
        # assemble: whatever a parser let through is dropped at the end, in every list
        bad = {"venue": "KAL", "question": "Will Stripe remain private through 2026?", "prob": 0.9, "vol_usd": 1.0,
               "end": "2026-12-31", "rule": "confirmation", "url": "u"}
        good = dict(bad, question="Stripe confirms an IPO before Jan 1, 2027?", prob=0.1)
        only_bad = dict(big, odds=[dict(bad, venue="PM")])
        out = pre.assemble([], {"odds": {"Stripe": [dict(bad, venue="PM")]}, "extra": {"Stripe": [dict(bad, venue="PM")]},
                                "brackets": {}, "largest": only_bad}, {"Stripe": [bad, good]})
        self.assertEqual([(e["company"], [o["question"] for o in e["odds"]]) for e in out],
                         [("Stripe", ["Stripe confirms an IPO before Jan 1, 2027?"])])   # an emptied topic is not shown

    def test_largest_ipo_entry(self):
        e = self.pm["largest"]
        self.assertEqual(set(e), ENTRY_KEYS | {"kind"})
        self.assertEqual(e["company"], "Largest IPO of 2026")
        self.assertEqual(e["kind"], "topic")                        # a market question, not a company
        self.assertEqual(e["anchor"], {"round_date": None, "round_val_usd_bn": None, "filed_status": None})
        self.assertEqual((e["venues"], e["brackets"]), ([], []))
        self.assertEqual([(o["question"], o["prob"]) for o in e["odds"]],
                         [("Will Anthropic have the highest IPO Market Cap 2026?", 0.523),
                          ("Will SpaceX have the highest IPO Market Cap 2026?", 0.465)])
        # xAI shows 0.255 in the feed but is inactive with a 0.01 / 0.50 book and no volume
        xai = next(m for ev in self.events if ev["slug"].startswith("largest-ipo") for m in ev["markets"]
                   if m["groupItemTitle"] == "xAI")
        self.assertEqual(json.loads(xai["outcomePrices"])[0], "0.255")
        self.assertEqual(pre.pm_yes_prob(xai), (None, "inactive"))
        self.assertLessEqual(len(e["odds"]), pre.PM_LARGEST_TOP)

    def test_non_seed_events_are_ignored(self):
        dump = json.dumps(self.pm)
        for word in ("Deepseek", "SB Energy", "occur in", "S&P 500", "first?"):
            self.assertNotIn(word, dump, word)
        self.assertEqual(sorted(self.pm["odds"]), ["Anthropic", "Discord", "OpenAI"])
        self.assertEqual(self.stats["pm_events"], len(self.events))
        self.assertNotIn("pm_page_full", self.stats)
        self.assertNotIn("errors", self.stats)

    def test_incoherent_and_thin_sets(self):
        def event(slug, probs, volume=50000.0, **kw):
            ms = [pm_market(p, groupItemTitle=f"${i}B–${i + 1}B", groupItemThreshold=str(i)) for i, p in enumerate(probs)]
            return dict({"slug": slug, "title": "Stripe IPO Closing Market Cap", "volume": volume, "markets": ms}, **kw)
        stats = {}
        pm = pre.parse_pm_events([event("stripe-ipo-a", [0.5, 0.5, 0.5, 0.5]), event("stripe-ipo-b", [0.3, 0.3, 0.3], volume=900.0),
                                  event("stripe-ipo-c", [0.6, 0.4]), event("stripe-ipo-d", [0.1, 0.1, 0.1])], stats=stats)
        self.assertEqual(pm["brackets"], {})
        self.assertEqual(stats["pm_sets_rejected"], {"stripe-ipo-a": "probabilities sum to 2.00",
                                                     "stripe-ipo-b": "volume $900 under $5,000",
                                                     "stripe-ipo-c": "fewer than 3 buckets",
                                                     "stripe-ipo-d": "probabilities sum to 0.30"})
        dead_val = event("stripe-ipo-f", [0.9, 0.9, 0.9], title="What will Stripe's IPO valuation be?")
        self.assertEqual(pre.parse_pm_events([dead_val]), {"odds": {}, "extra": {}, "brackets": {}, "largest": None})
        good = pre.parse_pm_events([event("stripe-ipo-e", [0.2, 0.5, 0.3])])
        self.assertEqual(good["brackets"]["Stripe"], [{"label": "0B–1B", "prob": 0.2}, {"label": "1B–2B", "prob": 0.5},
                                                      {"label": "2B–3B", "prob": 0.3}])

    def test_slim_keeps_everything_the_parser_reads(self):
        fat = copy.deepcopy(self.events)
        for ev in fat:
            ev["description"] = "x" * 500
            for m in ev["markets"]:
                m["clobTokenIds"] = '["1", "2"]'
        slim = pre.slim_pm_events(fat)
        self.assertEqual(slim, self.events)
        self.assertEqual(pre.slim_pm_events(slim), slim)
        self.assertEqual(pre.parse_pm_events(slim), self.pm)
        self.assertEqual(pre.slim_pm_events([None, 3, {"slug": "a", "markets": ["x", {"question": "q", "zz": 1}]}]),
                         [{"slug": "a", "markets": [{"question": "q"}]}])

    def test_garbage_never_raises(self):
        empty = {"odds": {}, "extra": {}, "brackets": {}, "largest": None}
        for bad in (None, [], [1, "x", None], {"a": 1}, [{}], [{"slug": "anthropic-ipo-by", "title": "Anthropic IPO by __?"}],
                    [{"slug": "anthropic-ipo-by", "title": "Anthropic IPO by __?", "markets": [None, 5, {}]}]):
            self.assertEqual(pre.parse_pm_events(bad), empty, bad)
        stats = {}
        pre.parse_pm_events([{"slug": f"x-{i}", "title": "t"} for i in range(pre.PM_PAGE_LIMIT)], stats=stats)
        self.assertTrue(stats["pm_page_full"])


class TestKalshi(unittest.TestCase):
    def test_mid(self):
        self.assertEqual(pre.kalshi_mid("0.6600", "0.7000"), 0.68)
        self.assertEqual(pre.kalshi_mid("0.0100", "0.0200"), 0.015)
        self.assertEqual(pre.kalshi_mid("0.0000", "0.0100"), 0.005)
        self.assertEqual(pre.kalshi_mid(0.83, 0.90), 0.865)
        self.assertIsNone(pre.kalshi_mid("0.0000", "1.0000"))       # empty book (closed / finalized markets)
        self.assertIsNone(pre.kalshi_mid("0.0000", "0.9900"))
        self.assertIsNone(pre.kalshi_mid("0.1000", "0.5000"))       # spread 0.40
        self.assertIsNone(pre.kalshi_mid("0.7000", "0.6000"))       # crossed
        for bid, ask in ((None, "0.5"), ("0.5", None), ("", ""), ("x", "0.5"), ("0.5", "1.5")):
            self.assertIsNone(pre.kalshi_mid(bid, ask), (bid, ask))

    def test_anthropic_series(self):
        stats = {}
        rows = pre.parse_kalshi_markets(load("pre_kalshi_KXIPOANTHROPIC.json"), "KXIPOANTHROPIC", stats)
        self.assertEqual([(r["end"], r["prob"]) for r in rows],
                         [("2026-10-31", 0.015), ("2026-11-30", 0.6), ("2026-12-31", 0.68), ("2027-03-31", 0.855)])
        jan = rows[2]
        self.assertEqual(set(jan), ODDS_KEYS)
        self.assertEqual(jan["question"], "Anthropic confirms an IPO before Jan 1, 2027?")
        self.assertEqual((jan["venue"], jan["rule"]), ("KAL", "confirmation"))
        self.assertEqual(jan["vol_usd"], 258999.85)                 # contracts × $1 face
        self.assertEqual(jan["url"], "https://kalshi.com/markets/kxipoanthropic")
        self.assertEqual(stats["kalshi_markets_skipped"], {"not active": 3})   # 1 closed + 2 finalized
        self.assertEqual(stats["rungs_thinned"], 4)                 # Oct 17 / Oct 24 under 1%; Feb, Mar by volume

    def test_other_series(self):
        rows = pre.parse_kalshi_markets(load("pre_kalshi_KXIPOOPENAI.json"), "KXIPOOPENAI")
        self.assertEqual([(r["end"], r["prob"]) for r in rows],
                         [("2026-11-30", 0.025), ("2026-12-31", 0.025), ("2027-01-31", 0.055), ("2027-05-31", 0.54)])
        self.assertEqual(rows[0]["rule"], "confirmation")           # title says "When will OpenAI IPO?", rules say confirms
        rows = pre.parse_kalshi_markets(load("pre_kalshi_KXIPOOURA.json"), "KXIPOOURA")
        self.assertEqual([r["prob"] for r in rows], [0.085, 0.48, 0.81, 0.865])
        self.assertEqual(rows[0]["question"], "Oura Health Oy confirms an IPO before Jan 1, 2027?")
        rows = pre.parse_kalshi_markets(load("pre_kalshi_KXSTRIPEIPO.json"), "KXSTRIPEIPO")
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["end"], "2027-05-31")             # longest-dated rung always kept

    def test_question_and_rule_fallbacks(self):
        m = {"title": "When will X IPO?", "yes_sub_title": "Before Jan 1, 2027", "status": "active", "result": "",
             "yes_bid_dollars": "0.40", "yes_ask_dollars": "0.44", "volume_fp": "10.00", "close_time": "2027-01-01T04:59:00Z"}
        row = pre.parse_kalshi_markets({"markets": [m]}, "KXX")[0]
        self.assertEqual(row["question"], "When will X IPO? — Before Jan 1, 2027")
        self.assertEqual((row["prob"], row["vol_usd"], row["end"], row["rule"]), (0.42, 10.0, "2026-12-31", "confirmation"))
        m2 = dict(m, rules_primary="If X begins trading on a US exchange before Jan 1, 2027, then the market resolves to Yes.")
        row = pre.parse_kalshi_markets({"markets": [m2]}, "KXX")[0]
        self.assertEqual((row["rule"], row["question"]), ("first trade", "X begins trading on a US exchange before Jan 1, 2027?"))

    def test_malformed_never_raises(self):
        for bad in (None, [], "x", {}, {"markets": None}, {"markets": "x"}):
            stats = {}
            self.assertEqual(pre.parse_kalshi_markets(bad, "KXX", stats), [])
            self.assertEqual(stats["errors"], ["kalshi KXX: no markets list"])
        stats = {}
        self.assertEqual(pre.parse_kalshi_markets({"cursor": "abc", "markets": [None, 3, {"status": "active"}]}, "KXX", stats), [])
        self.assertEqual(stats, {"kalshi_more_pages": ["KXX"],
                                 "kalshi_markets_skipped": {"malformed": 2, "no usable book": 1}})


class TestLadderAndDates(unittest.TestCase):
    @staticmethod
    def rung(end, prob, vol=0.0):
        return {"end": end, "prob": prob, "vol_usd": vol}

    def test_select_rungs(self):
        r = self.rung
        rows = [r("2026-12-31", 0.70, 9), r("2026-10-15", 0.0005, 99), r("2026-11-30", 0.52, 3), r("2026-10-31", 0.0045, 50)]
        self.assertEqual([x["end"] for x in pre.select_rungs(rows)], ["2026-11-30", "2026-12-31"])
        self.assertEqual(pre.select_rungs([r("2026-10-15", 0.001), r("2026-10-31", 0.004)]), [r("2026-10-31", 0.004)])
        many = [r(f"2027-{m:02d}-01", 0.1 * m, vol) for m, vol in ((1, 5), (2, 50), (3, 1), (4, 40), (5, 30), (6, 2))]
        self.assertEqual([x["end"] for x in pre.select_rungs(many)],
                         ["2027-02-01", "2027-04-01", "2027-05-01", "2027-06-01"])   # last + the 3 most traded
        self.assertEqual(len(pre.select_rungs(many, max_rungs=2)), 2)
        self.assertEqual(pre.select_rungs([]), [])
        self.assertEqual(pre.select_rungs([{"end": "2027-01-01", "prob": None}]), [])
        stats = {}
        pre.select_rungs(many, stats=stats)
        self.assertEqual(stats, {"rungs_thinned": 2})

    def test_et_day(self):
        self.assertEqual(pre.et_day("2027-01-01T04:59:00Z"), "2026-12-31")     # 11:59 PM ET, standard time
        self.assertEqual(pre.et_day("2026-11-01T03:59:00Z"), "2026-10-31")     # 11:59 PM ET, daylight time
        self.assertEqual(pre.et_day("2026-12-31T00:00:00Z"), "2026-12-31")     # bare date written as midnight UTC
        self.assertEqual(pre.et_day("2026-06-01T21:08:16.043Z"), "2026-06-01")
        self.assertEqual(pre.et_day("2026-12-31"), "2026-12-31")
        for blank in (None, "", "garbage"):
            self.assertIsNone(pre.et_day(blank))


class TestFetch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = ic.IPO_DIR
        ic.set_data_dir(Path(self._tmp.name) / "ipo")

    def tearDown(self):
        ic.set_data_dir(self._old)
        self._tmp.cleanup()

    def by_company(self, out):
        return {e["company"]: e for e in out["pre_ipo"]}

    def test_contract_and_shape(self):
        self.assertEqual(set(pre.SOURCE), {"id", "name", "url", "kind", "markets"})
        self.assertEqual((pre.SOURCE["id"], pre.SOURCE["kind"]), ("preipo", "market_implied"))
        http = FakeHttp()
        out = pre.fetch(http, TODAY)
        self.assertEqual(set(out), {"pre_ipo", "sources", "stats"})
        self.assertEqual([e["company"] for e in out["pre_ipo"]],
                         ["Anthropic", "OpenAI", "Oura", "Stripe", "Discord", "Largest IPO of 2026"])
        for e in out["pre_ipo"]:
            topic = e["company"].startswith("Largest IPO")
            self.assertEqual(set(e), ENTRY_KEYS | ({"kind"} if topic else set()))
            self.assertEqual(e.get("kind"), "topic" if topic else None)
            self.assertEqual(e["anchor"]["filed_status"] is None, topic)     # only the topic has no filing stage
            self.assertEqual(set(e["anchor"]), ANCHOR_KEYS)
            self.assertTrue(all(set(v) == VENUE_KEYS for v in e["venues"]))
            self.assertTrue(all(set(o) == ODDS_KEYS for o in e["odds"]))
            self.assertTrue(all(0.0 <= o["prob"] <= 1.0 and o["venue"] in ("PM", "KAL") for o in e["odds"]))
            self.assertTrue(all(o["rule"] in ("first trade", "confirmation", "pricing", pre.RULE_LARGEST)
                                for o in e["odds"]))
            # the topic pays on whose IPO is the largest — its hover must not say "first trade"
            self.assertEqual({o["rule"] for o in e["odds"]} == {pre.RULE_LARGEST}, topic)
            self.assertFalse([o["question"] for o in e["odds"] if pre.pm_negated(o["question"])])
            self.assertTrue(all(v["unit"] in ("val_usd_bn", "per_share") and v["quality"] in "ABCD" for v in e["venues"]))
        json.dumps(out, allow_nan=False)
        self.assertEqual(http.n_requests, 11)                       # 4 Hyperliquid + 1 Polymarket + 6 Kalshi
        self.assertEqual(http.calls[:5], ["hl:perpDexs", "hl:io", "hl:xyz", "hl:para", "pm"])
        # the Sources footer says what the odds leave out (fetch_ipo carries a feed's run_note)
        pm_src = next(x for x in out["sources"] if x["id"] == "polymarket")
        self.assertEqual(out["stats"]["pm_not_ipo_dropped"], 4)
        self.assertEqual(pm_src["run_note"], "4 'will not IPO by' markets left out of the odds "
                                             "(their Yes is the chance of no listing)")
        self.assertNotIn("run_note", next(x for x in out["sources"] if x["id"] == "hyperliquid"))
        self.assertEqual(out["stats"]["hl_dexes_scanned"], ["io", "xyz", "para"])

    def test_units_quality_and_order(self):
        e = self.by_company(pre.fetch(FakeHttp(), TODAY))
        self.assertEqual([(v["venue"], v["unit"], v["quality"]) for v in e["Anthropic"]["venues"]], [("HL-io", "val_usd_bn", "A")])
        self.assertEqual([(v["venue"], v["unit"], v["quality"]) for v in e["OpenAI"]["venues"]], [("HL-io", "val_usd_bn", "B")])
        self.assertEqual([(v["venue"], v["unit"], v["quality"]) for v in e["Oura"]["venues"]], [("HL-xyz", "per_share", "D")])
        self.assertEqual(e["Stripe"]["venues"], [])
        self.assertEqual([o["venue"] for o in e["Anthropic"]["odds"]], ["PM"] * 4 + ["KAL"] * 4 + ["PM"] * 2)
        self.assertEqual([o["rule"] for o in e["Anthropic"]["odds"]],
                         ["first trade"] * 4 + ["confirmation"] * 4 + ["pricing", "pricing"])
        self.assertEqual([o["venue"] for o in e["Oura"]["odds"]], ["KAL"] * 4)          # its "not IPO" row is gone
        self.assertEqual(e["Anthropic"]["anchor"], {"round_date": "2026-05-28", "round_val_usd_bn": 965.0, "filed_status": "private"})
        self.assertEqual(e["OpenAI"]["anchor"]["round_val_usd_bn"], 852.0)
        self.assertEqual(e["Oura"]["anchor"], {"round_date": None, "round_val_usd_bn": None, "filed_status": "s1"})
        self.assertEqual(len(e["Anthropic"]["brackets"]), 9)
        self.assertEqual([o["venue"] for o in e["Stripe"]["odds"]], ["KAL"] * 4)        # Polymarket books dead

    def test_listed_names_and_post_listing_prices_stay_out(self):
        out = pre.fetch(FakeHttp(), TODAY)
        dump = json.dumps(out["pre_ipo"])
        for word in ("SPCX", "CBRS", "Cerebras", "SHEIN", "UNITREE"):
            self.assertNotIn(word, dump, word)
        self.assertNotIn("SpaceX", [e["company"] for e in out["pre_ipo"]])
        self.assertEqual(sorted(out["stats"]["hl_skipped_listed"]), ["xyz:CBRS", "xyz:SPCX"])
        self.assertEqual(out["stats"]["hl_delisted"], ["para:ANTH"])
        low = json.dumps(out).lower()
        for banned in ("fair" + " value", "fair" + "-value", "upside", "consensus", "price" + " target"):
            self.assertNotIn(banned, low, banned)
        keys = {k for e in out["pre_ipo"] for part in ([e] + e["venues"] + e["odds"] + e["brackets"]) for k in part}
        self.assertFalse(keys & {"rating", "target", "listing", "last", "close", "day1_close", "issue_price"})
        src = (Path(pre.__file__).read_text("utf-8") + Path(__file__).read_text("utf-8")).lower()
        self.assertNotIn("fair" + " value", src)

    def test_sources_and_history(self):
        out = pre.fetch(FakeHttp(), TODAY)
        subs = {s["id"]: s for s in out["sources"]}
        self.assertEqual(sorted(subs), ["hyperliquid", "kalshi", "polymarket"])
        for s in subs.values():
            self.assertEqual((s["status"], s["kind"], s["fetched_at"], s["error"]), ("ok", "market_implied", ASOF, None))
        self.assertEqual((subs["hyperliquid"]["rows"], subs["kalshi"]["rows"]), (3, 16))
        self.assertEqual(subs["polymarket"]["rows"],
                         sum(1 for e in out["pre_ipo"] for o in e["odds"] if o["venue"] == "PM")
                         + sum(len(e["brackets"]) for e in out["pre_ipo"]))
        # two seed series have no fixture (HTTP 404): noted, the rest still returned
        self.assertEqual([x for x in out["stats"]["errors"] if "kalshi" in x],
                         ["kalshi KXDATABRICKS: HTTP 404", "kalshi KXIPODISCORD: HTTP 404"])
        hist = ic.read_history("preipo", days=5)
        self.assertEqual([d for d, _ in hist], [TODAY])
        self.assertEqual(hist[0][1], {"pre_ipo": out["pre_ipo"]})
        self.assertTrue((ic.HISTORY_DIR / "preipo" / "20261013.json").exists())

    def test_offline_replay_writes_no_history(self):
        out = pre.fetch(FakeHttp(offline=True), TODAY)
        self.assertEqual(len(out["pre_ipo"]), 6)
        self.assertEqual(ic.read_history("preipo"), [])

    def test_one_host_down_keeps_the_others(self):
        out = pre.fetch(FakeHttp(fail={"pm": 500}), TODAY)
        subs = {s["id"]: s for s in out["sources"]}
        self.assertEqual((subs["polymarket"]["status"], subs["polymarket"]["rows"]), ("failed", 0))
        self.assertIn("HTTP 500", subs["polymarket"]["error"])
        self.assertEqual((subs["hyperliquid"]["status"], subs["kalshi"]["status"]), ("ok", "ok"))
        e = self.by_company(out)
        self.assertEqual(sorted(e), ["Anthropic", "OpenAI", "Oura", "Stripe"])
        self.assertEqual({o["venue"] for o in e["Anthropic"]["odds"]}, {"KAL"})
        self.assertEqual(e["Anthropic"]["brackets"], [])

        out = pre.fetch(FakeHttp(fail={"hl:perpDexs": "raise"}), TODAY)
        subs = {s["id"]: s for s in out["sources"]}
        self.assertEqual((subs["hyperliquid"]["status"], subs["polymarket"]["status"]), ("failed", "ok"))
        self.assertTrue(all(e["venues"] == [] for e in out["pre_ipo"]))

    def test_dex_list_failure_still_scans_the_default_dexes(self):
        http = FakeHttp(fail={"hl:perpDexs": 500, "hl:xyz": "raise"})
        out = pre.fetch(http, TODAY)
        self.assertEqual(out["stats"]["hl_dexes_scanned"], ["io", "xyz"])
        e = self.by_company(out)
        self.assertEqual(len(e["Anthropic"]["venues"]), 1)          # io read
        self.assertEqual(e["Oura"]["venues"], [])                   # xyz lost on its own
        self.assertEqual({s["id"]: s["status"] for s in out["sources"]}["hyperliquid"], "ok")

    def test_all_hosts_down_raises(self):
        fail = {"hl:perpDexs": "raise", "pm": "raise"}
        fail.update({f"kalshi:{s['kalshi']}": "raise" for s in pre.SEEDS if s.get("kalshi")})
        http = FakeHttp(fail=fail)
        with self.assertRaises(ic.IpoFetchError) as cm:
            pre.fetch(http, TODAY)
        self.assertIn("all three venues failed", str(cm.exception))
        self.assertEqual(http.calls.count("kalshi:KXIPOANTHROPIC") + http.calls.count("kalshi:KXIPOOPENAI"), 2)
        self.assertEqual(len([c for c in http.calls if c.startswith("kalshi:")]), 2)   # stops after two timeouts
        self.assertEqual(ic.read_history("preipo"), [])

    def test_garbage_bodies_do_not_raise(self):
        body = {k: "<html>blocked</html>" for k in BODY}
        with self.assertRaises(ic.IpoFetchError):
            pre.fetch(FakeHttp(body=body), TODAY)                   # nothing parseable anywhere -> failed source
        body = {"hl:io": "[]", "hl:xyz": '{"a": 1}', "hl:para": "null", "pm": "[]",
                "kalshi:KXIPOANTHROPIC": '{"markets": [1, 2]}'}
        out = pre.fetch(FakeHttp(body=body), TODAY)
        self.assertEqual([e["company"] for e in out["pre_ipo"]], ["OpenAI", "Oura", "Stripe"])   # Kalshi rows only
        self.assertEqual(ic.read_history("preipo")[0][1]["pre_ipo"], out["pre_ipo"])

    def test_raw_archive_is_slimmed_in_place(self):
        day = ic.RAW_DIR / "preipo" / dt.date.today().strftime("%Y%m%d")
        pre._shrink_raw("pm_events_ipo", [{"slug": "a"}])           # nothing archived -> nothing created
        self.assertFalse(day.exists())
        day.mkdir(parents=True)
        (day / "pm_events_ipo.json").write_text(json.dumps([{"slug": "a", "description": "x" * 5000}]), "utf-8")
        pre._shrink_raw("pm_events_ipo", pre.slim_pm_events([{"slug": "a", "description": "x" * 5000, "markets": []}]))
        self.assertEqual(json.loads((day / "pm_events_ipo.json").read_text("utf-8")), [{"slug": "a", "markets": []}])


if __name__ == "__main__":
    unittest.main()
