"""Offline tests for pipeline/build_mrm_cards.py — the Model Hub's compact card feed
(web/data/mrm_cards.json, schema 1). No network; every feed here is synthetic and written to a
temp dir, except one smoke test that only READS the real feed when it is present.

What is locked down (the output contract the browser reads):
  * clip N: longer than N -> first N-1 characters + one ellipsis, strings stripped first;
  * the tab -> nav-hash map (Companies shown as Markets; Patterns and Model Hub special cases);
  * the vintage gate, identical to build_mrm_hub.fwd(): forward days >= 5 AND numeric mean_ret and
    spy_ret; returns in percent; oldest -> newest; last 24; pending = rows younger than 5 days;
  * limitations: a list stays a list, a str becomes paragraphs (sentences when it has no blank line);
  * missing or malformed blocks give null / [] / {} — never a KeyError — and every CARD key is present;
  * main(): atomic write, --check writes nothing, an unreadable feed leaves the old file alone.

Hand computation for the vintage rows (fractions in the feed, percent on the card):
  mean_ret 0.0464, spy_ret 0.0123 -> ret 4.64, spy 1.23, excess 100*(0.0464 - 0.0123) = 3.41
  two vintages with excess +4.00 and -3.00 -> n 2, beat 1, mean 0.50
"""
import contextlib
import copy
import io
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import build_mrm_cards as B  # noqa: E402

try:                                            # the cards must tie to the hub's own forward record
    import build_mrm_hub as H  # noqa: E402
except Exception:                               # noqa: BLE001
    H = None


def hist(date, days, ret=None, spy=None, n=3):
    fw = {"days": days}
    if ret is not None:
        fw["mean_ret"] = ret
    if spy is not None:
        fw["spy_ret"] = spy
    if days >= 5 and ret is not None:
        fw["n"] = n
    return {"date": date, "version": "v1", "n": n, "forward": fw}


def model(mid="M-001", **over):
    """A small but fully populated feed entry (the shapes the real feed uses)."""
    m = {
        "id": mid, "name": "Test model", "status": "production (note)", "status_kind": "production",
        "version": "v2", "owner": "Owner", "created": "2026-09-09T10:00:00", "category": "Equity",
        "asset_class": "US equities", "tier": 2, "materiality": {"rating": "Medium"},
        "complexity": {"rating": "High"},
        "classification": {"effective_class": "model", "class": "model", "subtype": "ml",
                           "tests": {"complex": None, "decision_use": True}, "rationale": "why " * 100},
        "frequency": {"scoring": "weekly", "scoring_note": "n" * 300, "data_refresh": "daily",
                      "retrain": "quarterly", "revalidation": "12m", "monitoring": "monthly"},
        "cadence": {"retrain_months": 3, "revalidate_months": 12, "monitor": "monthly",
                    "last_retrain": "2026-09-09", "next_retrain": "2026-12-09", "last_validation": "2026-09-17",
                    "next_validation": "2027-09-17", "overdue_retrain": False, "overdue_validation": False,
                    "last_validation_source": "both", "last_validation_card": "2026-09-17"},
        "summary": {"class_label": "Model · ML/Stat", "region": ["US", "India"], "problem": "P", "method_name": "MN",
                    "method": "M", "horizon": "H", "universe": "U", "inputs_short": "I", "output_short": "O",
                    "used_for": ["a", "b", "c", "d"], "perf": [["l1", "v1"], ["l2", "v2"]],
                    "surface": {"tab": "Daily Picks", "face": "Picks"}, "top_picks": []},
        "development": {"purpose": "p" * 400, "limitations": ["one", "two"],
                        "summary": {"verdict": "dv", "evidence": [{"label": "L", "value": "V", "vs": "S"}],
                                    "caveats": ["c1", "c2"], "build": {"version": "v2", "commit": "abc"}}},
        "validation": {"date": "2026-09-17T00:00:00", "rating": "FIT", "validator": "V" * 200,
                       "summary": {"verdict": "vv", "may_use": ["m1"], "must_not": ["n1"], "top_findings": []},
                       "observations": [{"id": "V-01"}, {"id": "V-02"}]},
        "triggers": [{"id": "t1", "name": "Trigger", "state": "ok", "value": 3, "threshold": 5, "since": None,
                      "note": "n" * 200}],
        "versions": [{"v": "v1", "date": "2026-09-01T00:00", "summary": "s" * 300}],
        "links": {"repo": "https://example.org/x", "code": "code/x.py", "code_note": "a note", "evidence": ["a"]},
        "data_sources": [{"name": "Source", "pit": True}],
        "monitoring": {"series": []},
        "outputs": None, "outputs_status": "empty", "outputs_history": [], "outputs_note": None,
    }
    m.update(over)
    return m


def feed(*models, **kw):
    return {"schema_version": 3, "run_date": "2026-09-30", "as_of": "2026-09-29", "models": list(models), **kw}


class ClipTests(unittest.TestCase):
    def test_short_and_exact_length_unchanged(self):
        self.assertEqual(B.clip("hello", 140), "hello")
        self.assertEqual(B.clip("a" * 140, 140), "a" * 140)

    def test_long_is_cut_at_n_minus_1_plus_one_ellipsis(self):
        out = B.clip("a" * 141, 140)
        self.assertEqual(len(out), 140)
        self.assertEqual(out, "a" * 139 + "…")
        self.assertEqual(B.clip("abcdefghij", 5), "abcd…")

    def test_strips_before_measuring(self):
        self.assertEqual(B.clip("  hello  ", 140), "hello")
        self.assertEqual(B.clip("xxxxx   ", 5), "xxxxx")

    def test_nothing_gives_none(self):
        for v in (None, "", "   ", [], {}, True, float("nan")):
            self.assertIsNone(B.clip(v, 10), repr(v))
        self.assertEqual(B.clip(12, 10), "12")

    def test_day_takes_first_ten_characters(self):
        self.assertEqual(B.day("2026-09-29T10:00:00+08:00"), "2026-09-29")
        self.assertEqual(B.day("2026-09-29"), "2026-09-29")
        self.assertIsNone(B.day(None))


class SurfaceTests(unittest.TestCase):
    MAP = {"Companies": "#rotation", "Options": "#options", "Options Picks": "#opicks",
           "Option Pricer": "#models", "Strategy Board": "#optstrat", "OI": "#oi", "Daily Picks": "#picks",
           "Highs & Lows": "#highlow", "Gap": "#gap", "Swing Scanner": "#swing", "Moving Averages": "#ma",
           "Volume Climax": "#volume", "IBD": "#ibd_summary", "Paper": "#paper", "Macro": "#macro", "FX": "#fx"}

    @staticmethod
    def surf(tab, face, mid="M-001"):
        return B.surface_of({"id": mid, "summary": {"surface": {"tab": tab, "face": face}}})

    def test_every_mapped_tab(self):
        for tab, href in self.MAP.items():
            self.assertEqual(self.surf(tab, "Some face")["href"], href, tab)

    def test_companies_is_shown_as_markets(self):
        s = self.surf("Companies", "◆ Capital")
        self.assertEqual(s, {"tab": "Companies", "face": "◆ Capital", "label": "Markets · ◆ Capital", "href": "#rotation"})
        self.assertEqual(self.surf("Options", "Chain")["label"], "Options · Chain")

    def test_patterns_candles_versus_chart_patterns(self):
        self.assertEqual(self.surf("Patterns", "Candles")["href"], "#candles")
        self.assertEqual(self.surf("Patterns", "Candlestick flags")["href"], "#candles")
        self.assertEqual(self.surf("Patterns", "Chart patterns")["href"], "#chartpat")

    def test_model_hub_outputs_versus_other_faces(self):
        self.assertEqual(self.surf("Model Hub", "Outputs", "M-022")["href"], "#mrm/M-022/outputs")
        self.assertEqual(self.surf("Model Hub", "Models", "M-019")["href"], "#mrm/M-019")
        self.assertIsNone(B.surface_href("Model Hub", "Outputs", None))

    def test_unmapped_tab_has_null_href_and_keeps_its_label(self):
        s = self.surf("Brand New Tab", "Face")
        self.assertIsNone(s["href"])
        self.assertEqual(s["label"], "Brand New Tab · Face")

    def test_missing_surface_keeps_all_four_keys(self):
        for m in ({"id": "X"}, {"id": "X", "summary": {}}, {"id": "X", "summary": {"surface": "oops"}}):
            self.assertEqual(B.surface_of(m), {"tab": None, "face": None, "label": None, "href": None})
        self.assertEqual(self.surf("Gap", None)["label"], "Gap")


class VintageTests(unittest.TestCase):
    @staticmethod
    def m(rows, status="ok"):
        return {"outputs_status": status, "outputs_history": rows}

    def test_days_gate_4_versus_5(self):
        rows = [hist("2026-09-01", 4, 0.02, 0.01), hist("2026-09-02", 5, 0.03, 0.01)]
        v, pending, unscored = B.vintages_of(self.m(rows))
        self.assertEqual([x["date"] for x in v], ["2026-09-02"])
        self.assertEqual((pending, unscored), (1, 0))

    def test_non_numeric_spy_return_is_not_a_vintage_and_not_pending(self):
        rows = [hist("2026-09-01", 9, 0.02, 0.01)]
        for bad in (None, "n/a", [0.01]):
            r = copy.deepcopy(rows) + [hist("2026-09-02", 9, 0.02, 0.01)]
            r[1]["forward"]["spy_ret"] = bad
            v, pending, unscored = B.vintages_of(self.m(r))
            self.assertEqual([x["date"] for x in v], ["2026-09-01"], repr(bad))
            self.assertEqual((pending, unscored), (0, 1))          # old enough, but nothing to score it with
        r = [hist("2026-09-01", 9, 0.02, 0.01)]
        r[0]["forward"]["mean_ret"] = "0.02"
        self.assertEqual(B.vintages_of(self.m(r)), ([], 0, 1))

    def test_empty_or_missing_outputs_status_gives_nothing(self):
        rows = [hist("2026-09-01", 9, 0.02, 0.01), hist("2026-09-02", 2)]
        self.assertEqual(B.vintages_of(self.m(rows, "empty")), ([], 0, 0))
        self.assertEqual(B.vintages_of({"outputs_history": rows}), ([], 0, 0))
        self.assertEqual(B.vintages_of(self.m(rows, "")), ([], 0, 0))

    def test_returns_are_percent_and_rounded(self):
        v, _, _ = B.vintages_of(self.m([hist("2026-09-01", 10, 0.0464, 0.0123, n=7)]))
        self.assertEqual(v, [{"date": "2026-09-01", "days": 10, "n": 7, "ret": 4.64, "spy": 1.23, "excess": 3.41}])

    def test_negative_zero_is_normalised(self):
        v, _, _ = B.vintages_of(self.m([hist("2026-09-01", 10, 0.0100000001, 0.0100000002)]))
        self.assertEqual(v[0]["excess"], 0.0)
        self.assertEqual(math.copysign(1, v[0]["excess"]), 1.0)

    def test_oldest_first_and_last_24_kept(self):
        rows = [hist(f"2026-08-{d:02d}", 10, 0.01, 0.0) for d in range(30, 0, -1)]      # feed order: newest first
        v, _, _ = B.vintages_of(self.m(rows))
        self.assertEqual(len(v), 24)
        self.assertEqual(v[0]["date"], "2026-08-07")
        self.assertEqual(v[-1]["date"], "2026-08-30")
        self.assertEqual([x["date"] for x in v], sorted(x["date"] for x in v))

    def test_pending_counts_every_young_row(self):
        rows = [hist("2026-09-01", 9, 0.02, 0.01), hist("2026-09-02", 0), hist("2026-09-03", 4, 0.01, 0.0),
                {"date": "2026-09-04"}, hist("2026-09-05", 1)]
        v, pending, unscored = B.vintages_of(self.m(rows))
        self.assertEqual((len(v), pending, unscored), (1, 4, 0))   # no as_of to age them by: taken as young

    def test_an_old_row_with_no_forward_return_is_unscored_not_pending(self):
        """"Too young to score" is only true of a young list. With the feed's as_of to age a row by, an old
        vintage the engine never scored is counted apart from the ones that are merely waiting."""
        rows = [hist("2026-09-01", 9, 0.02, 0.01),            # a scored vintage
                hist("2026-09-02", 0),                         # 28 days old, no forward days: never scored
                {"date": "2026-09-10"},                        # 20 days old, no forward block at all
                {"date": "2026-09-29"},                        # 1 day old: waiting
                hist("2026-09-27", 3, 0.01, 0.0)]              # forward says 3 days: waiting
        v, pending, unscored = B.vintages_of(self.m(rows), "2026-09-30")
        self.assertEqual((len(v), pending, unscored), (1, 2, 2))
        c = B.card({"id": "M-9", "outputs_status": "ok", "outputs_history": rows}, "2026-09-30")
        self.assertEqual((c["vintages_pending"], c["vintages_unscored"]), (2, 2))

    @unittest.skipIf(H is None, "build_mrm_hub is not importable")
    def test_ties_to_the_hub_forward_record(self):
        rows = [hist("2026-09-01", 3, 0.5, 0.0), hist("2026-09-02", 5, 0.05, 0.01), hist("2026-09-03", 9, -0.02, 0.01),
                hist("2026-09-04", 12, 0.0464, 0.0123), hist("2026-09-05", 20, 0.03, None), hist("2026-09-08", 4, 0.9, 0.0)]
        m = self.m(rows)
        f, (v, _, _) = H.fwd(m), B.vintages_of(m)
        self.assertEqual(len(v), f["n"])
        self.assertEqual(sum(1 for x in v if x["excess"] > 0), f["beat"])
        self.assertAlmostEqual(sum(x["excess"] for x in v) / len(v), f["mean_excess"], delta=0.02)
        self.assertIsNone(H.fwd(self.m(rows, "empty")))
        self.assertEqual(B.vintages_of(self.m(rows, "empty"))[0], [])


class LimitsTests(unittest.TestCase):
    def test_list_stays_a_list_first_four_clipped_and_counted_before_the_cut(self):
        m = {"development": {"limitations": ["x" * 300, "b", "  ", "c", "d", "e", "f"]}}
        out, n = B.limits_of(m)
        self.assertEqual(n, 6)                                   # the blank entry is not a limitation
        self.assertEqual([len(x) for x in out], [220, 1, 1, 1])
        self.assertTrue(out[0].endswith("…"))

    def test_string_becomes_paragraphs_on_blank_lines(self):
        self.assertEqual(B.limit_items("A one. And more.\n\nB two.\n  \nC three."),
                         ["A one. And more.", "B two.", "C three."])
        self.assertEqual(B.limit_items("A\r\n\r\nB"), ["A", "B"])

    def test_single_paragraph_string_falls_back_to_sentences(self):
        self.assertEqual(B.limit_items("No dividends. No forward-return evidence. Small regions give thin medians."),
                         ["No dividends.", "No forward-return evidence.", "Small regions give thin medians."])

    def test_sentence_split_never_cuts_inside_a_sentence(self):
        self.assertEqual(B.limit_items("Masked for banks, e.g. Financials are dropped. Second point."),
                         ["Masked for banks, e.g. Financials are dropped.", "Second point."])
        self.assertEqual(B.limit_items("Covers 2.3% of names. Next one."), ["Covers 2.3% of names.", "Next one."])
        self.assertEqual(B.limit_items("First. growth_share is backwards. Third."),
                         ["First.", "growth_share is backwards.", "Third."])
        self.assertEqual(B.limit_items("a small lower-case sentence. and another"), ["a small lower-case sentence. and another"])

    def test_sentence_fallback_can_be_switched_off(self):
        with mock.patch.object(B, "SENTENCE_FALLBACK", False):
            self.assertEqual(B.limit_items("One. Two. Three."), ["One. Two. Three."])

    def test_absent_or_wrong_type_is_empty(self):
        for v in (None, 5, {}, "", "  "):
            self.assertEqual(B.limits_of({"development": {"limitations": v}}), ([], 0), repr(v))
        self.assertEqual(B.limits_of({}), ([], 0))


class FindingsTests(unittest.TestCase):
    def test_dict_rows_are_copied_with_normalised_severity(self):
        r = B.finding_row({"id": "V-21", "severity": "LOW", "title": "t" * 200, "extra": 1})
        self.assertEqual((r["id"], r["severity"], len(r["title"])), ("V-21", "Low", 140))
        self.assertEqual(set(r), {"id", "severity", "title"})

    def test_leading_severity_word(self):
        self.assertEqual(B.finding_row("HIGH — no forward test exists."),
                         {"id": None, "severity": "High", "title": "no forward test exists."})
        self.assertEqual(B.finding_row("MEDIUM - printed levels are leveraged")["severity"], "Medium")
        self.assertEqual(B.finding_row("HIGH (corrected) — the cost of debt")["title"], "(corrected) the cost of debt")

    def test_leading_code(self):
        self.assertEqual(B.finding_row("H-1 NSE tags are a fork."), {"id": "H-1", "severity": "High", "title": "NSE tags are a fork."})
        self.assertEqual(B.finding_row("M-2 Cost inherits theo prices")["severity"], "Medium")
        self.assertEqual(B.finding_row("L-12 Thin India sample")["id"], "L-12")

    def test_inline_id_and_severity(self):
        r = B.finding_row("Survivorship is not measurable (F-V3-01, High): every figure is an upper bound.")
        self.assertEqual((r["id"], r["severity"]), ("F-V3-01", "High"))
        self.assertTrue(r["title"].startswith("Survivorship"))

    def test_plain_sentence_and_lookalikes_keep_id_and_severity_null(self):
        for s in ("No forward P&L test exists.", "M-021 was retired last month", "HIGH-frequency data — is noisy",
                  "Low volume names are excluded", "H-1B visas"):
            r = B.finding_row(s)
            self.assertEqual((r["id"], r["severity"], r["title"]), (None, None, s), s)

    def test_first_three_rows_only_and_blanks_skipped(self):
        m = {"validation": {"summary": {"top_findings": ["a", "", None, "b", "c", "d"]}}}
        self.assertEqual([r["title"] for r in B.findings_of(m)], ["a", "b", "c"])
        self.assertEqual(B.findings_of({}), [])


class CardTests(unittest.TestCase):
    def test_missing_blocks_give_null_or_empty_never_keyerror(self):
        c = B.card({"id": "X-9"})
        self.assertEqual(set(c), set(B.CARD_KEYS))
        self.assertEqual(list(c), list(B.CARD_KEYS))              # contract order
        self.assertEqual(c["id"], "X-9")
        self.assertEqual((c["cls"], c["stage"]), ("model", "other"))
        for k in ("name", "kind", "class_label", "tier", "materiality", "complexity", "status", "version", "owner",
                  "created", "category", "asset_class", "problem", "method_name", "method", "horizon", "universe",
                  "inputs", "output", "purpose", "out", "verdict", "dev_verdict", "class_why", "build"):
            self.assertIsNone(c[k], k)
        for k in ("region", "used_for", "may_use", "must_not", "perf", "evidence", "caveats", "limits", "findings_top",
                  "tool_findings", "triggers", "vintages", "versions", "sources", "series"):
            self.assertEqual(c[k], [], k)
        for k in ("limits_n", "observations_n", "vintages_pending", "vintages_unscored"):
            self.assertEqual(c[k], 0, k)
        self.assertEqual((c["links"], c["tests"]), ({}, {}))
        self.assertEqual(c["freq"]["scoring"], "n/a")
        self.assertEqual(c["freq"]["label"], "Not scheduled")
        self.assertEqual(c["rating"], {"full": None, "date": None, "validator": None})
        self.assertEqual(c["cadence"], {k: None for k in B.CADENCE_KEYS})
        json.dumps(c, allow_nan=False)

    def test_malformed_blocks_do_not_raise(self):
        junk = {"id": "M-9", "summary": [], "validation": None, "development": "x", "frequency": "daily",
                "outputs": [], "classification": 5, "cadence": [], "links": None, "triggers": {"a": 1},
                "versions": "v1", "data_sources": [None, 3, {"name": None}], "monitoring": {"series": "x"},
                "outputs_history": "nope", "outputs_status": "ok", "materiality": "High", "tier": "two"}
        c = B.card(junk)
        self.assertEqual(set(c), set(B.CARD_KEYS))
        self.assertIsNone(c["out"])
        self.assertEqual((c["triggers"], c["versions"], c["sources"], c["vintages"]), ([], [], [], []))
        r = B.card({"id": "M-9", "outputs": {"recommendations": "x"}, "outputs_history": [None, 3, {"forward": "x"}],
                    "outputs_status": "ok", "triggers": [None, {"value": [1]}]})
        self.assertEqual(r["out"]["n"], 0)
        self.assertEqual(r["vintages_pending"], 1)               # the {"forward": "x"} row has no days
        self.assertEqual(r["triggers"][0]["value"], None)

    def test_class_precedence_and_id_prefix(self):
        f = lambda cl, mid="M-1": B.class_of({"id": mid, "classification": cl})   # noqa: E731
        self.assertEqual(f({"effective_class": "tool", "class": "model"}), "tool")
        self.assertEqual(f({"effective_class": "Model", "class": "tool"}), "model")
        self.assertEqual(f({"class": "tool"}), "tool")
        self.assertEqual(f({"effective_class": "weird", "class": "tool"}), "tool")
        self.assertEqual(f({}, "T-004"), "tool")
        self.assertEqual(f(None, "M-004"), "model")

    def test_kind_map(self):
        k = lambda s: B.kind_of({"classification": {"subtype": s}})   # noqa: E731
        self.assertEqual([k(s) for s in ("ml", "structural", "rule", "calculator", "data", "report")],
                         ["ML/Stat", "Structural", "Rule", "Calculator", "Data", "Report"])
        self.assertEqual(k("time_series"), "Time Series")
        self.assertIsNone(k(None))
        self.assertIsNone(B.kind_of({}))

    def test_stage(self):
        s = lambda v: B.stage_of({"status_kind": v})              # noqa: E731
        self.assertEqual([s(v) for v in ("production", "Research ", "context-only", "retired")],
                         ["production", "research", "context-only", "retired"])
        self.assertEqual((s("weird"), s(None), B.stage_of({})), ("other", "other", "other"))
        self.assertEqual(B.stage_of({"summary": {"status_kind": "retired"}}), "retired")

    def test_freq_buckets_and_labels(self):
        f = lambda v: B.freq_of({"frequency": {"scoring": v}})    # noqa: E731
        want = {"intraday": "Intraday", "daily": "Daily", "weekly": "Weekly", "monthly": "Monthly",
                "quarterly": "Quarterly", "on-demand": "On demand", "n/a": "Not scheduled"}
        for bucket, label in want.items():
            self.assertEqual((f(bucket)["scoring"], f(bucket)["label"]), (bucket, label))
        self.assertEqual(f("On demand")["scoring"], "on-demand")
        self.assertEqual(f("daily (data/x.parquet)")["scoring"], "daily")
        self.assertEqual(f("N/A (retired)")["scoring"], "n/a")
        for v in (None, "", "sometimes", 3):
            self.assertEqual(f(v)["scoring"], "n/a", repr(v))
        self.assertEqual(set(B.FREQ_LABEL), set(B.FREQ_ORDER))

    def test_freq_note_is_clipped_and_other_fields_pass_through(self):
        fr = B.freq_of(model())
        self.assertEqual(len(fr["note"]), 220)
        self.assertEqual((fr["data_refresh"], fr["retrain"], fr["revalidation"], fr["monitoring"]),
                         ("daily", "quarterly", "12m", "monthly"))

    def test_out_is_null_without_an_outputs_dict(self):
        for v in (None, [], "x", 0):
            self.assertIsNone(B.out_of({"outputs": v}))
        self.assertIsNone(B.out_of({}))

    def test_out_shape_top_eight_and_why_fallback(self):
        recs = [{"symbol": f"S{i}", "thesis": "t" * 200 if i == 0 else None} for i in range(12)]
        recs.insert(1, {"thesis": "no symbol"})                   # skipped: nothing to show
        m = {"outputs": {"as_of": "2026-09-29T00:00", "recommendations": recs, "n_basket": 10},
             "outputs_status": "ok", "outputs_note": "note",
             "summary": {"top_picks": [{"symbol": "S1", "thesis": "from top picks"}, {"symbol": "S2"}]}}
        o = B.out_of(m)
        self.assertEqual((o["as_of"], o["n"], o["n_basket"], o["status"], o["note"]), ("2026-09-29", 13, 10, "ok", "note"))
        self.assertEqual([r["s"] for r in o["top"]], [f"S{i}" for i in range(8)])
        self.assertEqual(len(o["top"][0]["why"]), 140)            # the row's own thesis, clipped
        self.assertEqual(o["top"][1]["why"], "from top picks")    # no row thesis: matching top pick
        self.assertIsNone(o["top"][2]["why"])                     # neither
        self.assertEqual(set(o), {"as_of", "n", "n_basket", "top", "status", "note", "prev", "new", "new_n", "dropped_n"})

    def test_out_uses_rows_when_there_is_no_recommendations_list(self):
        o = B.out_of({"outputs": {"rows": [{"symbol": "A"}, {"symbol": "B"}]}})
        self.assertEqual((o["n"], [r["s"] for r in o["top"]], o["n_basket"], o["as_of"]), (2, ["A", "B"], None, None))

    def test_rating_fallback_chain_and_no_class(self):
        v = {"date": "2026-09-17T00:00", "rating": "R1", "validator": "V" * 200, "summary": {"rating": "R2", "validator": "SV"}}
        m = {"summary": {"rating_note": "R0"}, "validation": v}
        self.assertEqual(B.rating_of(m)["full"], "R0")
        self.assertEqual(B.rating_of({"validation": v})["full"], "R1")
        self.assertEqual(B.rating_of({"validation": {"summary": {"rating": "R2"}}})["full"], "R2")
        self.assertIsNone(B.rating_of({"validation": {"summary": {"rating": None}}})["full"])
        r = B.rating_of(m)
        self.assertEqual((r["date"], len(r["validator"])), ("2026-09-17", 160))
        self.assertEqual(B.rating_of({"validation": {"summary": {"validator": "SV"}}})["validator"], "SV")
        self.assertEqual(set(r), {"full", "date", "validator"})

    def test_links_keep_only_non_empty_strings_and_skip_code_note(self):
        m = {"links": {"code": " code/x.py ", "code_note": "n", "evidence": ["a"], "empty": "", "blank": "  ",
                       "n": 3, "repo": "https://example.org"}}
        self.assertEqual(B.links_of(m), {"code": "code/x.py", "repo": "https://example.org"})

    def test_sources_first_seven_clip_and_pit_is_bool_or_null(self):
        m = {"data_sources": [{"name": "N" * 100, "pit": True}, {"name": "b", "pit": False}, {"name": "c", "pit": "yes"},
                              {"pit": True}, {"name": "d"}] + [{"name": f"s{i}"} for i in range(6)]}
        s = B.sources_of(m)
        self.assertEqual(len(s), 7)
        self.assertEqual(len(s[0]["name"]), 80)
        self.assertEqual([x["pit"] for x in s[:4]], [True, False, None, None])
        self.assertEqual(set(s[0]), {"name", "pit"})

    def test_series_first_two_last_24_points(self):
        pts = [[str(2000 + i), i / 10] for i in range(30)]
        m = {"monitoring": {"series": [{"name": "a", "points": pts}, {"name": "b", "points": pts[:3]}, {"name": "c", "points": pts}]}}
        s = B.series_of(m)
        self.assertEqual([x["name"] for x in s], ["a", "b"])
        self.assertEqual(len(s[0]["points"]), 24)
        self.assertEqual(s[0]["points"][-1], pts[-1])
        self.assertEqual(s[1]["points"], pts[:3])

    def test_cadence_has_exactly_the_contract_keys(self):
        c = B.card(model())["cadence"]
        self.assertEqual(list(c), list(B.CADENCE_KEYS))
        self.assertNotIn("last_validation_source", c)
        self.assertEqual(c["overdue_retrain"], False)

    def test_triggers_and_versions_are_trimmed_in_feed_order(self):
        t = B.card(model())["triggers"]
        self.assertEqual(list(t[0]), ["id", "name", "state", "value", "threshold", "since", "note"])
        self.assertEqual(len(t[0]["note"]), 140)
        v = B.card(model())["versions"]
        self.assertEqual((v[0]["v"], v[0]["date"], len(v[0]["summary"])), ("v1", "2026-09-01", 200))

    def test_lists_are_cut_and_clipped(self):
        c = B.card(model(**{"summary": {"used_for": list("abcde"), "perf": [[f"l{i}", f"v{i}"] for i in range(6)],
                                        "region": ["US"] * 20}}))
        self.assertEqual(c["used_for"], ["a", "b", "c"])
        self.assertEqual(len(c["perf"]), 4)
        self.assertEqual(len(c["region"]), 20)
        d = model()
        d["validation"]["summary"]["may_use"] = ["x" * 300] * 5
        d["validation"]["findings"] = ["f" * 300] * 6
        d["development"]["summary"]["evidence"] = [{"label": str(i), "value": "v", "vs": "s", "note": "n" * 200 if i == 0 else None}
                                                   for i in range(6)]
        c = B.card(d)
        self.assertEqual((len(c["may_use"]), len(c["may_use"][0])), (3, 200))
        self.assertEqual((len(c["tool_findings"]), len(c["tool_findings"][0])), (4, 200))
        self.assertEqual(len(c["evidence"]), 4)
        self.assertEqual(len(c["evidence"][0]["note"]), 140)
        self.assertEqual(set(c["evidence"][1]), {"label", "value", "vs", "note"})
        self.assertIsNone(c["evidence"][1]["note"])

    def test_clip_lengths_on_the_text_fields(self):
        c = B.card(model())
        self.assertEqual(len(c["purpose"]), 320)
        self.assertEqual(len(c["class_why"]), 320)
        self.assertEqual(c["created"], "2026-09-09")
        self.assertEqual(c["rating"]["date"], "2026-09-17")
        self.assertEqual(c["observations_n"], 2)
        self.assertEqual(c["build"], {"version": "v2", "commit": "abc"})
        self.assertEqual(c["tests"], {"complex": None, "decision_use": True})
        self.assertEqual(c["tier"], 2)
        self.assertEqual((c["materiality"], c["complexity"], c["stage"], c["kind"]), ("Medium", "High", "production", "ML/Stat"))

    def test_tier_is_int_or_null(self):
        t = lambda v: B.card({"id": "X", "tier": v})["tier"]      # noqa: E731
        self.assertEqual((t(2), t(2.0), t("3"), t(None), t("high"), t(True), t(2.5)), (2, 2, 3, None, None, None, None))


class BuildTests(unittest.TestCase):
    def test_top_level_shape(self):
        out = B.build(feed(model("T-001"), model("M-001"), model("M-022")))
        self.assertEqual(list(out), ["schema", "built_at", "run_date", "as_of", "src", "pins_default", "freq_order", "entries"])
        self.assertEqual(out["schema"], 1)
        self.assertTrue(out["built_at"].endswith("+08:00"))
        self.assertEqual((out["run_date"], out["as_of"]), ("2026-09-30", "2026-09-29"))
        self.assertEqual(out["src"], {"run_date": "2026-09-30", "as_of": "2026-09-29", "n": 3})
        self.assertEqual(out["freq_order"], ["intraday", "daily", "weekly", "monthly", "quarterly", "on-demand", "n/a"])

    def test_entries_follow_feed_order_and_pins_only_keep_existing_ids(self):
        out = B.build(feed(model("T-001"), model("M-001")))
        self.assertEqual(list(out["entries"]), ["T-001", "M-001"])
        self.assertEqual(out["pins_default"], ["M-001"])
        self.assertEqual(B.build(feed(model("T-001")))["pins_default"], [])

    def test_models_without_an_id_are_skipped_but_counted_in_src(self):
        out = B.build(feed(model("M-001"), {"name": "no id"}, "junk"))
        self.assertEqual(list(out["entries"]), ["M-001"])
        self.assertEqual(out["src"]["n"], 3)

    def test_output_is_strict_json_even_with_non_finite_numbers(self):
        m = model()
        m["triggers"][0]["value"] = float("nan")
        m["cadence"]["retrain_months"] = float("inf")
        m["monitoring"]["series"] = [{"name": "s", "points": [["2020", float("nan")]]}]
        m["outputs_status"] = "ok"
        m["outputs_history"] = [hist("2026-09-01", 9, float("nan"), 0.01)]
        txt = B.dumps(B.build(feed(m)))
        back = json.loads(txt)                                   # would raise on a bare NaN token
        e = back["entries"]["M-001"]
        self.assertIsNone(e["triggers"][0]["value"])
        self.assertIsNone(e["cadence"]["retrain_months"])
        self.assertEqual(e["series"][0]["points"], [["2020", None]])
        self.assertNotIn("NaN", txt)

    def test_unicode_is_written_as_is(self):
        txt = B.dumps(B.build(feed(model())))
        self.assertIn("Model · ML/Stat", txt)


class SelfCheckTests(unittest.TestCase):
    @staticmethod
    def cards_and_hub():
        m = model("M-011", outputs_status="ok", outputs=None,
                  outputs_history=[hist("2026-09-01", 9, 0.05, 0.01), hist("2026-09-02", 9, -0.02, 0.01)])
        cards = B.build(feed(m, model("T-001")))
        hub = {"run_date": "2026-09-30", "entries": {"M-011": {"fwd": {"n": 2, "mean_excess": 0.5, "beat": 1}},
                                                     "T-001": {"fwd": None}}}
        return cards, hub

    def state(self, cards, hub, size=(1000, 500)):
        return {r[0]: r for r in B.self_checks(cards, hub, size)}

    def test_all_pass_on_a_consistent_pair(self):
        cards, hub = self.cards_and_hub()
        res = self.state(cards, hub)
        self.assertEqual([res[i][2] for i in (1, 2, 3, 4, 5)], ["ok"] * 5, res)

    def test_tie_out_catches_count_beat_and_mean_mismatches(self):
        for change, needle in (({"n": 3}, "vintages vs hub fwd.n"), ({"beat": 2}, "beat"), ({"mean_excess": 0.6}, "mean excess")):
            cards, hub = self.cards_and_hub()
            hub["entries"]["M-011"]["fwd"].update(change)
            r = self.state(cards, hub)[1]
            self.assertEqual(r[2], "fail", change)
            self.assertIn(needle, r[3])

    def test_tie_out_catches_vintages_where_the_hub_has_none(self):
        cards, hub = self.cards_and_hub()
        hub["entries"]["M-011"]["fwd"] = None
        self.assertEqual(self.state(cards, hub)[1][2], "fail")

    def test_tie_out_is_skipped_without_a_hub_file(self):
        cards, _ = self.cards_and_hub()
        for hub in (None, {}, {"entries": []}):
            self.assertEqual(self.state(cards, hub)[1][2], "skip")

    def test_tie_out_with_more_than_24_scored_rows_expects_the_newest_24(self):
        m = model("M-011", outputs_status="ok", outputs_history=[hist(f"2026-08-{d:02d}", 9, 0.02, 0.0) for d in range(1, 29)])
        cards = B.build(feed(m))
        hub = {"entries": {"M-011": {"fwd": {"n": 28, "mean_excess": 2.0, "beat": 28}}}}
        self.assertEqual(self.state(cards, hub)[1][2], "ok")
        cards["entries"]["M-011"]["vintages"] = cards["entries"]["M-011"]["vintages"][:10]
        self.assertEqual(self.state(cards, hub)[1][2], "fail")

    def test_missing_or_extra_card_keys_fail_check_2(self):
        cards, hub = self.cards_and_hub()
        del cards["entries"]["T-001"]["tests"]
        self.assertEqual(self.state(cards, hub)[2][2], "fail")
        cards, hub = self.cards_and_hub()
        cards["entries"]["T-001"]["surprise"] = 1
        self.assertEqual(self.state(cards, hub)[2][2], "fail")

    def test_null_href_fails_check_4_and_names_the_tab(self):
        cards, hub = self.cards_and_hub()
        cards["entries"]["T-001"]["surface"]["href"] = None
        r = self.state(cards, hub)[4]
        self.assertEqual(r[2], "fail")
        self.assertIn("T-001", r[3])

    def test_pins_check(self):
        cards, hub = self.cards_and_hub()
        cards["pins_default"] = ["M-001", "M-022"]              # neither is in this feed
        self.assertEqual(self.state(cards, hub)[3][2], "fail")

    def test_size_states(self):
        cards, hub = self.cards_and_hub()
        self.assertEqual(self.state(cards, hub, (B.SIZE_TARGET - 1, 1))[5][2], "ok")
        self.assertEqual(self.state(cards, hub, (B.SIZE_TARGET + 1, 1))[5][2], "over")
        self.assertEqual(self.state(cards, hub, (B.SIZE_CAP, 1))[5][2], "fail")

    def test_coverage_counts_non_empty_values(self):
        cards, _ = self.cards_and_hub()
        cov = B.coverage(cards)
        self.assertEqual(cov["id"], 2)
        self.assertEqual(cov["vintages"], 1)                     # only M-011 has scored vintages
        self.assertEqual(cov["out"], 0)
        self.assertEqual(cov["limits_n"], 2)                     # both have two limitations
        self.assertEqual(cov["observations_n"], 2)
        self.assertEqual(cov["vintages_pending"], 0)             # a count of 0 is not "present"
        self.assertEqual(cov["rating.full"], 2)
        self.assertEqual(set(B.CARD_KEYS) - set(cov), set())


class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        m = model("M-011", outputs_status="ok", outputs_history=[hist("2026-09-01", 9, 0.05, 0.01), hist("2026-09-02", 9, -0.02, 0.01)])
        self.src = self.dir / "mrm_models.json"
        self.src.write_text(json.dumps(feed(m, model("T-001"), model("M-001"))))
        self.hub = self.dir / "mrm_hub.json"
        self.hub.write_text(json.dumps({"entries": {"M-011": {"fwd": {"n": 2, "mean_excess": 0.5, "beat": 1}}}}))
        self.out = self.dir / "mrm_cards.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *extra):
        argv = ["--src", str(self.src), "--out", str(self.out), "--hub", str(self.hub), *extra]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = B.main(argv)
        return rc, buf.getvalue()

    def test_writes_a_valid_file_and_leaves_no_temp_files(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual((data["schema"], list(data["entries"])), (1, ["M-011", "T-001", "M-001"]))
        self.assertEqual(len(data["entries"]["M-011"]["vintages"]), 2)
        self.assertIn("3 entries", out)
        self.assertNotIn("WARN", out)
        self.assertTrue(out.isascii(), "the engine-step log line must be plain ASCII")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["mrm_cards.json", "mrm_hub.json", "mrm_models.json"])

    def test_check_prints_and_writes_nothing(self):
        rc, out = self.run_main("--check")
        self.assertEqual(rc, 0)
        self.assertFalse(self.out.exists())
        for needle in ("self-checks", "coverage", "raw", "gzip", "vintages"):
            self.assertIn(needle, out)

    def test_check_exits_1_on_a_failed_check_but_a_normal_run_still_writes(self):
        self.hub.write_text(json.dumps({"entries": {"M-011": {"fwd": {"n": 5, "mean_excess": 0.5, "beat": 1}}}}))
        rc, out = self.run_main("--check")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL", out)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("WARN: build_mrm_cards: self-check 1", out)
        self.assertTrue(self.out.exists())

    def test_missing_hub_file_skips_the_tie_out_without_failing(self):
        self.hub.unlink()
        rc, out = self.run_main("--check")
        self.assertEqual(rc, 0)
        self.assertIn("SKIP", out)

    def test_unreadable_or_empty_feed_leaves_the_previous_file(self):
        self.out.write_text("previous")
        for bad in ("{not json", json.dumps({"models": []}), json.dumps({"no": "models"}), json.dumps([1, 2])):
            self.src.write_text(bad)
            rc, out = self.run_main()
            self.assertEqual(rc, 0)
            self.assertIn("left as it was", out)
            self.assertEqual(self.out.read_text(), "previous")
        self.src.write_text("{not json")
        self.assertEqual(self.run_main("--check")[0], 1)

    def test_a_second_run_replaces_the_file(self):
        self.run_main()
        first = json.loads(self.out.read_text())["built_at"]
        self.run_main()
        self.assertTrue(json.loads(self.out.read_text())["built_at"] >= first)

    def test_the_shim_style_call_with_an_empty_argv_parses(self):
        with mock.patch.object(B, "read_json", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(B.main([]), 0)


class RealFeedSmokeTests(unittest.TestCase):
    """Reads the real feed when present (never writes): structure must hold whatever the content."""

    @unittest.skipUnless(B.SRC.exists(), "no real feed in this checkout")
    def test_every_entry_has_every_key_and_the_file_is_strict_json(self):
        real = json.loads(B.SRC.read_text(encoding="utf-8"))
        cards = B.build(real)
        ids = [m["id"] for m in real["models"] if m.get("id")]
        self.assertEqual(list(cards["entries"]), ids)
        for i, c in cards["entries"].items():
            self.assertEqual(list(c), list(B.CARD_KEYS), i)
            self.assertIn(c["cls"], ("model", "tool"))
            self.assertIn(c["freq"]["scoring"], B.FREQ_ORDER)
            self.assertLessEqual(len(c["vintages"]), B.VINTAGE_CAP)
            self.assertEqual(c["vintages"], sorted(c["vintages"], key=lambda r: r["date"] or ""))
        json.loads(B.dumps(cards))



class ListChangeTest(unittest.TestCase):
    """out.prev / new / new_n / dropped_n: the list on screen against the list before it."""

    def model(self, hist):
        return {"id": "M-900", "outputs": {"as_of": "2026-09-29", "recommendations": [{"symbol": x} for x in ("AAA", "BBB", "CCC")]},
                "outputs_status": "ok", "outputs_history": hist}

    def test_new_and_dropped_against_the_previous_vintage(self):
        m = self.model([{"date": "2026-09-29", "picks": ["AAA", "BBB", "CCC"]},
                        {"date": "2026-09-28", "picks": ["BBB", "ZZZ", "YYY"]},
                        {"date": "2026-09-25", "picks": ["AAA"]}])
        out = B.out_of(m)
        self.assertEqual(out["prev"], "2026-09-28")            # the newest vintage BEFORE as_of, not the oldest
        self.assertEqual(out["new"], ["AAA", "CCC"])           # in the order of the current list
        self.assertEqual((out["new_n"], out["dropped_n"]), (2, 2))

    def test_history_order_does_not_matter(self):
        m = self.model([{"date": "2026-09-25", "picks": ["AAA"]}, {"date": "2026-09-28", "picks": ["AAA", "BBB", "CCC"]}])
        out = B.out_of(m)
        self.assertEqual((out["prev"], out["new"], out["new_n"], out["dropped_n"]), ("2026-09-28", [], 0, 0))

    def test_no_earlier_list_is_none_not_zero(self):
        for hist in ([], [{"date": "2026-09-29", "picks": ["AAA"]}], [{"date": "2026-09-28"}], None):
            out = B.out_of(self.model(hist))
            self.assertEqual((out["prev"], out["new"], out["new_n"], out["dropped_n"]), (None, [], None, None))

    def test_new_is_capped_at_twelve_but_counted_in_full(self):
        m = {"id": "M-901", "outputs": {"as_of": "2026-09-29", "recommendations": [{"symbol": f"S{i}"} for i in range(30)]},
             "outputs_history": [{"date": "2026-09-01", "picks": ["S0"]}]}
        out = B.out_of(m)
        self.assertEqual((len(out["new"]), out["new_n"]), (12, 29))

if __name__ == "__main__":
    unittest.main()
