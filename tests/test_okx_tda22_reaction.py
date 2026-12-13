import json
import unittest

from src.okx_tda22_reaction import at_leg_extreme, reaction_status
from src.okx_tda22_verify import FIXTURE, audit_rows


class TestReaction(unittest.TestCase):
    def setUp(self):
        self.bars = [
            {"t": i * 900, "l": lo, "h": hi}
            for i, (lo, hi) in enumerate([(6, 18), (8, 15), (9, 14), (3, 21)])
        ]
        self.q = dict(swing_at=0, touch_at=1800, shift_close=3600,
                      direction="long", extreme=9,
                      working_poi=dict(tf="4h", state="active", available_at=0, low=7, high=16))

    def status(self):
        return reaction_status(self.q, self.bars, [b["t"] for b in self.bars])

    def test_long_higher_low_is_not_the_head(self):
        self.assertEqual(self.status(), "earlier_deeper_extreme")

    def test_short_lower_high_is_not_the_head(self):
        self.q.update(direction="short", extreme=14)
        self.assertEqual(self.status(), "earlier_deeper_extreme")
        self.bars[1]["h"] = 13
        self.assertEqual(self.status(), "leg_extreme")

    def test_new_pivot_resets_leg(self):
        self.q["swing_at"] = 900
        self.assertEqual(self.status(), "leg_extreme")

    def test_equal_or_deeper_retest_allowed_during_continuous_visit(self):
        for low in (9, 10):
            self.bars[1]["l"] = low
            self.assertEqual(self.status(), "leg_extreme")

    def test_data_after_touch_cannot_change_incoming_leg(self):
        self.bars.pop()
        self.assertEqual(self.status(), "earlier_deeper_extreme")
        self.bars.append({"t": 2700, "l": 1, "h": 99})
        self.assertEqual(self.status(), "earlier_deeper_extreme")

    def test_missing_bar_or_wrong_extreme_stops_replay(self):
        self.q["extreme"] = 7
        with self.assertRaises(ValueError):
            self.status()
        self.q["extreme"] = 9
        del self.bars[1]
        with self.assertRaises(ValueError):
            self.status()

    def test_key_route_unchanged(self):
        self.q["working_poi"] = {"tf": "KEY"}
        self.assertEqual(self.status(), "key_unchanged")

    def test_no_outcome_dependency(self):
        self.q.update(status="win", r=3)
        initial = self.status()
        self.q.update(status="loss", r=-1)
        self.assertEqual(initial, self.status())
        self.assertTrue(at_leg_extreme("short", [7, 8, 8]))

    def test_archived_evidence_and_baseline_parity(self):
        events = audit_rows()
        fixture = json.loads(FIXTURE.read_text())
        self.assertEqual(set(fixture["decisions"]), {q["id"] for q in events})
        self.assertEqual(fixture["counts"], dict(leg_extreme=25, earlier_deeper_extreme=17,
                                                key_unchanged=2))
