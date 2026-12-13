import json
import unittest

from src.okx_tda22_replay import filter_events, old


class TestEventSelection(unittest.TestCase):
    def test_reject_late_anchor_keep_initial_and_key(self):
        bars = [dict(t=i * 900, l=low, h=20) for i, low in enumerate([12, 10, 7, 9])]
        zone = dict(tf="1h", state="active", kind="OB", low=6, high=11, available_at=0)
        event = dict(status="recognized", direction="long", swing_at=0, shift_close=4500,
                     touch_at=1800, extreme=7, origins=[zone], session=None, key_levels=[],
                     pivot_proxy=1, pivot_1_2_agree=True)
        late = dict(event, touch_at=2700, extreme=9)
        key = dict(late, origins=[], key_levels=[
            dict(kind="PDL", state="unswept_in_available_history", level=10, available_at=0)
        ])
        lines = map(json.dumps, [late, event, event, key])
        result, counts, rejected = filter_events(lines, {"15m": bars}, old.base.indexes({"15m": bars}))
        self.assertEqual(counts, {"leg_extreme": 1, "key_unchanged": 1, "earlier_deeper_extreme": 1})
        self.assertEqual([x["touch_at"] for x in result[4500]], [1800, 2700])
        self.assertEqual(rejected[0]["touch_at"], 2700)
        self.assertTrue(old.qualified(result[4500][0], "corroborated"))
        self.assertEqual(result[4500][1]["working_poi"]["tf"], "KEY")
