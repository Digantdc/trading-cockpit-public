"""Tests for pipeline/build_earnings_dd.py — validation, merge, reaction maths, shard hash (no network, no real data)."""
import copy, datetime, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import build_earnings_dd as b  # noqa: E402

D = datetime.date


def obj(**over):
    """A minimal valid deep dive."""
    o = {
        "s": "TEST", "name": "Test Corp", "as_of": "2026-11-11",
        "q": {"label": "Q3 2026", "end": "2026-09-30", "report": "2026-11-05", "call": "2026-11-05", "fy_note": None, "prior_label": "Q2 2026"},
        "verdict": {"grade": "solid", "one": "A good quarter.", "thesis": "intact", "thesis_why": "x", "tone": "steady",
                    "tone_shift": "same", "tone_why": "x", "takeaways": ["a", "b", "c"], "stressed": "x", "avoided": "y",
                    "watch": [{"what": "x", "when": "2027-Q1", "why": "y"}]},
        "headline": [{"k": "Revenue", "v": 240.0, "unit": "$M", "basis": "GAAP", "yoy": 10.0, "qoq": 2.0, "guide": "$225–235M",
                      "guide_lo": 225, "guide_hi": 235, "vs_guide": "beat", "note": "n", "src": 1}],
        "segments": None, "kpis": [], "guidance": {"items": [{"metric": "Revenue", "period": "Q4", "new": "$250M", "new_lo": 245,
                                                              "new_hi": 255, "prior": None, "prior_lo": None, "prior_hi": None,
                                                              "unit": "$M", "dir": "raised", "note": "", "src": 1}],
                                                   "style": "q", "style_change": None, "record": [], "gist": "g"},
        "bridge": None, "targets": [], "milestones": [], "contracts": [], "backlog": None,
        "highlighted": [{"what": "Record revenue", "why": "growth", "src": 1}],
        "downplayed": [{"what": "Receivables up", "tell": "working_capital", "evidence": "10-Q note 4", "sev": "m", "src": 2}],
        "flags": [{"id": i, "r": "g", "note": "", "src": 1} for i in b.FLAG_IDS],
        "speakers": [{"id": "ceo", "name": "A", "role": "CEO", "side": "mgmt"}],
        "said": [{"who": "ceo", "q": "Demand is strong.", "part": "prepared", "topic": "demand", "signal": "bullish", "why": "w", "src": 3}],
        "qa": [], "qa_stats": {"asked": 10, "direct": 6, "partial": 2, "deflected": 2, "note": ""}, "topics": [],
        "language": {"new": [], "gone": [], "hedging": "same", "note": ""},
        "risks": [{"what": "Customer concentration", "kind": "customer", "sev": "h", "prob": "m", "trend": "up", "evidence": "e", "mitigant": None, "src": 4}],
        "scenarios": {"horizon": "4q", "metric": "Revenue", "unit": "$M", "now": {"v": 900, "label": "ttm"},
                      "cases": [{"case": "best", "p": 0.25, "v": 1200}, {"case": "base", "p": 0.5, "v": 1000}, {"case": "worst", "p": 0.25, "v": 800}],
                      "anchor": "guide"},
        "read_across": [{"sym": "NVDA", "name": "NVIDIA", "dir": "pos", "read": "r"}],
        "links": {"release": "https://ir.example.com/q3", "deck": None, "transcript": None, "filing": None, "webcast": None, "ir": None},
        "sources": [{"id": i, "t": f"Source {i}", "u": f"https://www.sec.gov/doc{i}", "d": "2026-11-05", "kind": "release"} for i in (1, 2, 3, 4)],
        "conf": "h", "notes": "",
    }
    o.update(over)
    return o


class TestValidation(unittest.TestCase):
    def test_clean_object(self):
        fatal, item, warns = b.validate(obj())
        self.assertEqual(fatal, [])
        self.assertEqual(item, [])

    def test_banned_host_rejects_whole_object(self):
        o = obj()
        o["sources"][2]["u"] = "https://seekingalpha.com/article/123"
        fatal, _, _ = b.validate(o)
        self.assertTrue(any("banned host" in f for f in fatal))
        o = obj()
        o["links"]["transcript"] = "https://www.fool.com/earnings/call-transcripts/x"
        self.assertTrue(any("banned host" in f for f in b.validate(o)[0]))
        self.assertTrue(b.banned_url("https://m.benzinga.com/x"))
        self.assertFalse(b.banned_url("https://notfool.com.example.org/x"))

    def test_too_few_sources_is_fatal(self):
        o = obj(sources=obj()["sources"][:3])
        fatal, item, _ = b.validate(o)
        self.assertTrue(any("sources" in f for f in fatal))

    def test_src_ids_must_exist(self):
        o = obj()
        o["said"][0]["src"] = 9
        _, item, _ = b.validate(o)
        self.assertTrue(any(p == ("said", 0, "src") and how == "src" for p, _m, how in item))
        b.repair(o, item)
        self.assertIsNone(o["said"][0]["src"])
        self.assertEqual(len(o["said"]), 1)          # the quote survives, only the citation goes

    def test_bad_enum_and_number_drop_the_entry(self):
        o = obj()
        o["risks"].append({"what": "x", "kind": "weather", "sev": "h", "prob": "m", "trend": "up", "evidence": "", "mitigant": None, "src": 1})
        o["headline"].append({"k": "EPS", "v": "1.2", "unit": "$", "basis": "GAAP", "vs_guide": "none", "src": 1})
        _, item, _ = b.validate(o)
        self.assertTrue(any("weather" in m for _p, m, _h in item))
        self.assertTrue(any("not a number" in m for _p, m, _h in item))
        b.repair(o, item)
        self.assertEqual([r["kind"] for r in o["risks"]], ["customer"])
        self.assertEqual(len(o["headline"]), 1)

    def test_missing_flag_ids_warn(self):
        o = obj(flags=[{"id": "dilution", "r": "a", "note": "", "src": 1}])
        _, _, warns = b.validate(o)
        self.assertTrue(any("flags missing" in w for w in warns))

    def test_word_cap_warns_only(self):
        o = obj()
        o["verdict"]["one"] = " ".join(["word"] * 60)
        fatal, item, warns = b.validate(o)
        self.assertEqual((fatal, item), ([], []))
        self.assertTrue(any("verdict.one" in w and "cap 30" in w for w in warns))

    def test_rating_language(self):
        for s in ("We see a price target of $300", "The stock looks undervalued", "Analyst upgraded the shares to Buy",
                  "trades well below its fair value", "Overweight rating maintained"):
            self.assertTrue(b.rating_hit(s), s)
        for s in ("Customer-requested network upgrade delayed the hall", "Fair-value loss on assets held for sale",
                  "warrant fair value recorded as a reduction of revenue", "$4.5B unrecognized fair value",
                  "Moody's upgraded the notes to investment grade", "outperformed its own guide"):
            self.assertFalse(b.rating_hit(s), s)

    def test_scrub_drops_list_entry_blanks_top_field(self):
        o = obj()
        o["said"].append({"who": "ceo", "q": "Our price target math", "part": "qa", "topic": "other", "signal": "neutral", "why": "", "src": 1})
        o["verdict"]["avoided"] = "the stock is overvalued"
        notes = []
        o2, _ = b.scrub(o, (), False, notes)
        self.assertEqual(len(o2["said"]), 1)
        self.assertIsNone(o2["verdict"]["avoided"])
        self.assertEqual(o2["verdict"]["one"], "A good quarter.")
        self.assertEqual(len(notes), 2)


class TestMerge(unittest.TestCase):
    def test_newest_as_of_wins_and_quarters_kept(self):
        with tempfile.TemporaryDirectory() as td:
            old_out = b.OUT_DIR
            b.OUT_DIR = td
            try:
                q2 = obj(as_of="2026-08-10", q=dict(obj()["q"], end="2026-06-30", label="Q2 2026"))
                q3a = obj(as_of="2026-11-06")
                q3a["verdict"]["one"] = "first take"
                q3b = obj(as_of="2026-11-11")
                q3b["verdict"]["one"] = "second take"
                tie = obj(as_of="2026-11-11")
                tie["verdict"]["one"] = "refresh wins the tie"
                json.dump([q3b, q2], open(os.path.join(td, "E01.json"), "w"))
                json.dump([q3a], open(os.path.join(td, "E02.json"), "w"))
                rows, report, files = b.load_lanes()
                self.assertEqual(sorted(rows["TEST"]), ["2026-06-30", "2026-09-30"])
                self.assertEqual(rows["TEST"]["2026-09-30"]["verdict"]["one"], "second take")
                json.dump([tie], open(os.path.join(td, "R20261112-1.json"), "w"))
                rows, _, _ = b.load_lanes()
                self.assertEqual(rows["TEST"]["2026-09-30"]["verdict"]["one"], "refresh wins the tie")
                self.assertEqual(rows["TEST"]["2026-09-30"]["_grp"], b.LANE_GROUP["E01"])   # the refresh keeps the wave's group
            finally:
                b.OUT_DIR = old_out

    def test_fatal_object_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            old_out = b.OUT_DIR
            b.OUT_DIR = td
            try:
                bad = obj(s="BAD")
                bad["sources"][0]["u"] = "https://finance.yahoo.com/quote/BAD"
                json.dump([obj(), bad], open(os.path.join(td, "E01.json"), "w"))
                rows, report, _ = b.load_lanes()
                self.assertIn("TEST", rows)
                self.assertNotIn("BAD", rows)
            finally:
                b.OUT_DIR = old_out


def bars_from(closes, start=D(2026, 1, 5), opens=None, vols=None):
    d, out = start, {"d": [], "o": [], "c": [], "v": []}
    for i, c in enumerate(closes):
        while d.weekday() >= 5:
            d += datetime.timedelta(days=1)
        out["d"].append(d)
        out["c"].append(c)
        out["o"].append(opens[i] if opens else c)
        out["v"].append(vols[i] if vols else 100.0)
        d += datetime.timedelta(days=1)
    return out


class TestReaction(unittest.TestCase):
    def test_reaction_maths(self):
        closes = [100.0] * 30 + [110.0, 112.0, 108.0, 115.0, 120.0, 121.0, 125.0]
        opens = [100.0] * 30 + [104.0] + [0] * 6
        vols = [100.0] * 30 + [300.0] + [100.0] * 6
        bars = bars_from(closes, opens=opens, vols=vols)
        rd = bars["d"][30]
        r = b.reaction(bars, rd, [], None)
        self.assertAlmostEqual(r["d1"], 10.0)          # 100 → 110
        self.assertAlmostEqual(r["gap"], 4.0)          # open 104 vs prior close 100
        self.assertAlmostEqual(r["d5"], 20.0)          # 5th session (reaction day = 1) closes at 120
        self.assertAlmostEqual(r["since"], 25.0)       # latest close 125
        self.assertAlmostEqual(r["vol_x"], 3.0)        # 300 vs a 100 average
        self.assertEqual(r["prior"], bars["d"][29].isoformat())

    def test_typical_move_and_benchmark(self):
        closes = [100.0] * 10 + [105.0] + [105.0] * 9 + [94.5] + [94.5] * 9 + [99.225] + [99.225] * 5
        bars = bars_from(closes)
        ev = [bars["d"][10], bars["d"][20]]
        r = b.reaction(bars, bars["d"][30], ev, bars_from([200.0] * 30 + [202.0] + [202.0] * 5))
        self.assertAlmostEqual(r["d1"], 5.0)
        self.assertEqual(r["typ_n"], 2)
        self.assertAlmostEqual(r["typ"], 7.5)          # median of |+5|, |−10|
        self.assertAlmostEqual(r["spy"], 1.0)
        self.assertAlmostEqual(r["d5"], 5.0)           # session 5 = reaction index + 4 (exists: 36 bars)
        short = bars_from(closes[:33])
        self.assertIsNone(b.reaction(short, short["d"][30], [], None)["d5"])

    def test_reaction_date_on_holiday_rolls_forward(self):
        bars = bars_from([100.0] * 5 + [90.0] * 3)
        sat = bars["d"][4] + datetime.timedelta(days=1)
        while sat.weekday() != 5:
            sat += datetime.timedelta(days=1)
        r = b.reaction(bars, sat, [], None)
        self.assertAlmostEqual(r["d1"], -10.0)

    def test_rdate_of(self):
        self.assertEqual(b.rdate_of({"reaction_date": D(2026, 11, 6), "report_date": D(2026, 11, 5)}), D(2026, 11, 6))
        self.assertEqual(b.rdate_of({"reaction_date": None, "report_date": D(2026, 11, 5), "session": None}), D(2026, 11, 6))
        self.assertEqual(b.rdate_of({"reaction_date": None, "report_date": D(2026, 11, 5), "session": "before_open"}), D(2026, 11, 5))


class TestTV(unittest.TestCase):
    def test_shard_hash(self):
        def ref(sym):                                   # = fetch_financials.fnv1a / company_product.js plabShard
            h = 0x811C9DC5
            for ch in sym.encode():
                h = ((h ^ ch) * 0x01000193) & 0xFFFFFFFF
            return "%02x" % (h & 0xFF)
        for s in ("IREN", "AMD", "000660.KS", "NOVO-B.CO", "8035.T"):
            self.assertEqual(b.shard_of(s), ref(s))
        self.assertEqual(b.shard_of("IREN"), "d1")

    def test_fin_block_and_flags(self):
        n = 12
        rev = [100.0 * (1.1 ** i) for i in range(n)][::-1]        # newest first, as the shard stores it
        ni = [10.0] * n
        eps = [10.0 / (100 * (1.02 ** i)) for i in range(n)][::-1]
        fcf = [2.0] * n
        F = {"q": {"rev": rev, "gp": [x / 2 for x in rev], "ni": ni, "eps": eps, "fcf": fcf}, "ql": [f"q{i}" for i in range(n)][::-1],
             "qe": "2026-09-27", "est": {"rev_surp": 3.0, "eps_surp": 5.0}, "sh": 125.0}
        fb = b.fin_block(F, "2026-09-30")
        self.assertEqual(fb["ql"][0], "q0")                       # oldest → newest
        self.assertAlmostEqual(fb["gm"][-1], 50.0)
        self.assertAlmostEqual(fb["rev_yoy"][-1], (1.1 ** 4 - 1) * 100, places=4)
        self.assertAlmostEqual(fb["sh_yoy"][-1], (1.02 ** 4 - 1) * 100, places=3)
        self.assertAlmostEqual(fb["fcf_ni"], 0.2)
        self.assertEqual(fb["est"]["rev_surp"], 3.0)              # 3 days apart counts as the same quarter
        self.assertIsNone(b.fin_block(F, "2026-06-30")["est"]["rev_surp"])
        fl = {f["id"]: f["r"] for f in b.computed_flags(fb, {"dso": 120, "dso_p": 5, "dio": 30, "dio_p": 60})}
        self.assertEqual(fl["cash_vs_profit"], "a")
        self.assertEqual(fl["dilution"], "a")                     # +8.2% implied shares
        self.assertEqual(fl["receivables"], "a")
        self.assertEqual(fl["inventory"], "g")

    def test_implied_shares_guards(self):
        self.assertIsNone(b.implied_shares(10, 0.001, 100, None))     # eps too small
        self.assertIsNone(b.implied_shares(10, -0.5, 100, None))      # signs disagree
        self.assertIsNone(b.implied_shares(10, 0.1, 100, 10))         # 100 vs 10 today: unit mismatch
        self.assertAlmostEqual(b.implied_shares(10, 0.1, 100, 90), 100)

    def test_flag_counts_take_the_worse(self):
        o = {"flags": [{"id": "dilution", "r": "g"}, {"id": "non_gaap_gap", "r": "a"}]}
        c = b.flag_counts(o, [{"id": "dilution", "r": "r"}])
        self.assertEqual((c["r"], c["a"], c["g"]), (1, 1, 0))

    def test_clean_has_no_nan(self):
        s = json.dumps(b.clean({"a": float("nan"), "b": [1.23456789, float("inf")], "c": D(2026, 1, 1)}), allow_nan=False)
        self.assertIn('"a": null', s)



class DueRules(unittest.TestCase):
    """--due: universe from state/edd/universe.json, priority order, the previous deep dive for covered names."""

    def test_universe_excludes_lanes_adds_and_drops(self):
        with tempfile.TemporaryDirectory() as d:
            lanes, cfg = os.path.join(d, "lanes.json"), os.path.join(d, "u.json")
            json.dump({"L01": ["NVDA", "AMD"], "L10": ["LLY"], "L12": ["TSLA", "RKLB"]}, open(lanes, "w"))
            json.dump({"exclude_plab_lanes": {"L10": "healthcare"}, "add": ["ORCL"], "drop": ["RKLB"]}, open(cfg, "w"))
            old = b.PLAB_LANES, b.UNIVERSE_JSON
            b.PLAB_LANES, b.UNIVERSE_JSON = lanes, cfg
            try:
                self.assertEqual(b.edd_universe(), {"NVDA", "AMD", "TSLA", "ORCL"})
            finally:
                b.PLAB_LANES, b.UNIVERSE_JSON = old

    def test_priority_forced_covered_fresh_then_cap(self):
        today = D(2026, 11, 11)
        lr = lambda d: {"report_date": d}
        items = [("BIG_OLD", "w", lr(D(2026, 10, 14))), ("SMALL_NEW", "w", lr(D(2026, 11, 10))),
                 ("MID_NEW", "w", lr(D(2026, 11, 5))), ("COVERED", "w", lr(D(2026, 10, 20))), ("FORCED", "w", lr(D(2026, 10, 1)))]
        cv = {"BIG_OLD": ("a", "US", 900), "SMALL_NEW": ("b", "US", 10), "MID_NEW": ("c", "US", 50),
              "COVERED": ("d", "US", 1), "FORCED": ("e", "US", 1)}
        rows = {"COVERED": {"2026-06-30": obj(s="COVERED")}}
        order = [x[0] for x in b.due_priority(items, rows, cv, today, forced={"FORCED"})]
        self.assertEqual(order, ["FORCED", "COVERED", "MID_NEW", "SMALL_NEW", "BIG_OLD"])

    def test_prior_of_takes_newest_quarter_and_cuts_keys(self):
        rows = {"X": {"2026-03-31": obj(s="X", as_of="2026-05-01"), "2026-06-30": obj(s="X", as_of="2026-08-01")}}
        p = b.prior_of(rows, "X")
        self.assertEqual(p["as_of"], "2026-08-01")
        self.assertTrue(set(p) <= set(b.PRIOR_KEYS))
        self.assertNotIn("said", p)
        self.assertIsNone(b.prior_of(rows, "Y"))

    def test_run_caps(self):
        self.assertLessEqual(b.MAX_LANES, 3)
        self.assertGreater(b.DUE_DAYS, b.FRESH_DAYS)

if __name__ == "__main__":
    unittest.main()
