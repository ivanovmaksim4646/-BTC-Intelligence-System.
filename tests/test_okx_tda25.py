import unittest
from src.okx_tda25_replay import routes

class TestContext(unittest.TestCase):
    def test_synchronization(self):
        z = dict(tf="4h", state="active", direction="short", low=10, high=20, available_at=1)
        other = dict(z, tf="1h")
        q = dict(origins=[z, other], touch_at=2, extreme=18, key_levels=[])
        p = dict(direction="short", origin_poi=z, shift_evidence=q)
        self.assertEqual(routes(p), ["H4_H1_same_extreme"])
        for change in (dict(available_at=3), dict(high=17), dict(direction="long"), dict(state="full_fill")):
            q["origins"] = [z, dict(other, **change)]
            self.assertFalse(routes(p))
        q["key_levels"] = [dict(state="unswept_in_available_history", available_at=2)]
        self.assertEqual(routes(p), ["POI_plus_fresh_key_sweep"])
        q["key_levels"][0]["state"] = "previously_swept"
        self.assertFalse(routes(p))
