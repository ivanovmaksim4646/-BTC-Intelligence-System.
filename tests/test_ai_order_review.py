import unittest
from src.ai_order_review import audit_order, candidates, VENUE


class ReviewTests(unittest.TestCase):
    def test_fill_gap_ambiguity_and_tp(self):
        r = dict(source=VENUE, eligible_from=300, last_processed=600, entry=10,
                 take_profit=12, stop_loss=9, direction="long", issued_at_utc=200,
                 status="cancelled", cancel_reason="target_before_entry")
        bars = {600: dict(l=11, h=12)}
        self.assertEqual(audit_order(r, bars), "incomplete_history")
        bars[300] = dict(l=10.5, h=11)
        self.assertEqual(audit_order(r, bars), "target_before_entry")
        bars[600]["l"] = 10
        self.assertEqual(audit_order(r, bars), "intrabar_ambiguous")
        bars[600]["h"] = 11
        self.assertEqual(audit_order(r, bars), "review_entry_touch")
        self.assertEqual(audit_order(dict(r, status="win", fill_bar=600), bars), "fill_verified")

    def test_unissued_is_only_a_candidate(self):
        p = dict(direction="short", shift_close_utc=900, status="paper_candidate")
        gate = dict(source=VENUE, diagnostics=dict(latest_m5_close_s=900), structural_research=[p,p])
        later = dict(gate, diagnostics=dict(latest_m5_close_s=2700), structural_research=[])
        self.assertEqual(candidates([gate], [])["unissued_episodes"][0]["state"], "window_open")
        audit = candidates([gate, later], [])
        self.assertEqual(len(audit["unissued_episodes"]), 1)
        self.assertEqual(audit["unissued_episodes"][0]["state"], "review_unissued")
        self.assertIsNone(audit["confirmed_misses"])
        self.assertFalse(candidates([gate, later], [p])["unissued_episodes"])
