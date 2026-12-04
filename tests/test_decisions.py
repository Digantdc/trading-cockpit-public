"""Owner decision log: the store's state machine and the feed patch (2026-10-26). No network."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent / "model-risk-platform" / "pipeline"))
sys.path.insert(0, str(ROOT / "pipeline"))
import decisions_store as st   # noqa: E402
import decisions_sync as sy    # noqa: E402


def _item(i, rec=2):
    return {"id": f"D-00{i}", "model_id": f"M-00{i}", "title": "t", "question": "q",
            "options": ["keep", "change", "override"], "recommendation": "change it",
            "recommended_option": rec, "status": "open", "opened": "2026-09-03", "decided": None, "decision": None}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "decisions.json")
        json.dump({"version": "1.0", "items": [_item(1), _item(2), _item(3, rec=None)]}, open(self.path, "w"))
        self._old = st.PATH
        st.PATH = self.path

    def tearDown(self):
        st.PATH = self._old

    def test_approve_takes_recommended_option(self):
        x = st.decide("D-001", "approve", note="ok", via="hub")
        self.assertEqual((x["status"], x["verdict"], x["chosen_option"]), ("decided", "approved", 2))
        self.assertEqual(x["action"]["state"], "todo")
        self.assertTrue(x["decision"].startswith("Approved: change"))
        self.assertEqual(x["history"][-1]["event"], "approved")

    def test_choose_other_and_choose_recommended(self):
        self.assertEqual(st.decide("D-001", "option", 3)["verdict"], "other")
        self.assertEqual(st.decide("D-002", "option", 2)["verdict"], "approved")

    def test_reject_has_no_action(self):
        x = st.decide("D-002", "reject")
        self.assertEqual((x["verdict"], x["chosen_option"], x["action"]["state"]), ("rejected", None, "none"))

    def test_guards(self):
        with self.assertRaises(st.DecisionError):
            st.decide("D-003", "approve")              # no recommended option
        with self.assertRaises(st.DecisionError):
            st.decide("D-001", "option", 9)            # out of range
        with self.assertRaises(st.DecisionError):
            st.decide("D-404", "approve")
        st.decide("D-001", "approve")
        with self.assertRaises(st.DecisionError):
            st.decide("D-001", "reject")               # already decided
        with self.assertRaises(st.DecisionError):
            st.set_action("D-002", "done")             # still open

    def test_reopen_only_until_work_starts(self):
        st.decide("D-001", "approve")
        st.set_action("D-001", "doing", summary="working")
        with self.assertRaises(st.DecisionError):
            st.reopen("D-001")
        x = st.reopen("D-001", force=True)
        self.assertEqual((x["status"], x["verdict"], x["action"]), ("open", None, None))
        self.assertEqual([h["event"] for h in x["history"]], ["approved", "action", "reopened"])

    def test_waiting_keeps_until_then_clears(self):
        st.decide("D-001", "approve")
        x = st.set_action("D-001", "waiting", until="60 sessions")
        self.assertEqual(x["action"]["until"], "60 sessions")
        x = st.set_action("D-001", "done", evidence="v2")
        self.assertNotIn("until", x["action"])
        self.assertEqual(x["action"]["evidence"], "v2")

    def test_file_stays_valid_json_with_history(self):
        st.decide("D-001", "approve")
        doc = json.load(open(self.path))
        self.assertEqual(doc["version"], "1.1")
        self.assertEqual(len(doc["items"]), 3)


class SyncTest(unittest.TestCase):
    def test_patch_feed_counts_open_per_entry(self):
        feed = {"models": [{"id": "M-001"}, {"id": "M-002"}], "summary": {"open_decisions": 9},
                "meta": {"counts": {"open_decisions": 9}}}
        items = [dict(_item(1), status="decided"), _item(2)]
        n = sy.patch_feed(feed, items)
        self.assertEqual(n, 1)
        self.assertEqual([m["decisions_open"] for m in feed["models"]], [0, 1])
        self.assertEqual(feed["summary"]["open_decisions"], 1)
        self.assertEqual(feed["meta"]["counts"]["open_decisions"], 1)
        self.assertIs(feed["decisions"], items)


if __name__ == "__main__":
    unittest.main()
