import unittest
from src.okx_deviation_episode_research import episodes, route_geometry, preferred_confirmation

B = {"low": 90, "high": 110, "confirmed_at": 0}
S = 900

def bar(i, l, h, c):
    return dict(t=i*S, l=l, h=h, c=c)

class EpisodeTests(unittest.TestCase):
    def test_later_opposite_sweep_after_reclaim(self):
        rows = [bar(0, 89, 100, 94), bar(1, 95, 105, 100), bar(2, 100, 112, 108)]
        result = episodes(B, rows, S, 3*S)
        self.assertEqual(result["phase"], "reclaimed")
        self.assertEqual(result["current"]["direction"], "short")
        self.assertEqual(result["current"]["extreme"], 112)
        self.assertEqual(result["past"][0]["direction"], "long")

    def test_no_future_and_outside_close_not_retirement(self):
        rows = [bar(0, 88, 100, 89), bar(1, 87, 95, 93)]
        first = episodes(B, rows, S, S)
        self.assertEqual(first["phase"], "excursion")
        self.assertEqual(first["current"]["extreme"], 88)
        later = episodes(B, rows, S, 2*S)
        self.assertEqual(later["phase"], "reclaimed")
        self.assertEqual(later["current"]["extreme"], 87)

    def test_double_edge_ambiguous(self):
        self.assertEqual(episodes(B, [bar(0, 88, 112, 100)], S, S)["phase"],
                         "ambiguous_intrabar_order")

    def test_gap(self):
        self.assertEqual(episodes(B, [bar(1, 88, 100, 95)], S, 2*S)["phase"],
                         "history_unverified")

    def test_same_side_new_episode_after_inside(self):
        rows = [bar(0, 87, 100, 94), bar(1, 93, 105, 100), bar(2, 89, 100, 94)]
        result = episodes(B, rows, S, 3*S)
        self.assertEqual(result["current"]["extreme"], 89)
        self.assertEqual(result["past"][0]["extreme"], 87)

    def test_m15_and_h1_separate_routes(self):
        episode = episodes(B, [bar(0, 100, 112, 108)], S, S)["current"]
        for tf in ("15m", "1h"):
            q = dict(tf=tf, direction="short", touch_at=0, extreme=112,
                     shift_close=3600 if tf=="1h" else 1800)
            self.assertTrue(route_geometry(B, episode, q, 105, 113, 90, 3600)["eligible"])
            self.assertFalse(route_geometry(B, episode, q, 105, 111, 90, 3600)["eligible"])

    def test_no_trade_before_reclaim(self):
        e = episodes(B, [bar(0, 100, 112, 111)], S, S)["current"]
        q = dict(tf="15m", direction="short", touch_at=0, extreme=112, shift_close=1800)
        self.assertFalse(route_geometry(B, e, q, 105, 113, 90, 1800)["eligible"])

    def test_h1_priority_without_future_confirmation(self):
        episode = episodes(B, [bar(0, 100, 105, 104), bar(1, 103, 112, 108)], S, 2*S)["current"]
        m15 = dict(tf="15m", direction="short", touch_at=900, extreme=112, shift_close=2700)
        h1 = dict(tf="1h", direction="short", touch_at=0, extreme=112, shift_close=7200)
        for tf in ("1d", "4h"):
            def choose(shifts, at):
                return preferred_confirmation(B, episode, shifts, 105, 113, 90, at, tf)
            self.assertEqual(choose([m15, h1], 3600)["shift"]["tf"], "15m")
            self.assertIsNone(choose([h1], 3600))
            self.assertEqual(choose([h1], 7200)["shift"]["tf"], "1h")
            self.assertEqual(choose([m15, h1], 7200)["shift"]["tf"], "1h")

    def test_unswept_and_open_candle_do_not_create_episode(self):
        result = episodes(B, [bar(0, 95, 105, 100), bar(1, 88, 105, 94)], S, S)
        self.assertEqual(result["phase"], "inside_unswept")
        self.assertIsNone(result["current"])

    def test_opposite_sweep_without_reclaim_is_ambiguous(self):
        rows = [bar(0, 88, 101, 89), bar(1, 89, 112, 108)]
        result = episodes(B, rows, S, 2*S)
        self.assertEqual(result["phase"], "opposite_before_reclaim")
        self.assertIsNone(result["current"])

    def test_reject_wrong_shift_direction_and_future_close(self):
        e = episodes(B, [bar(0, 100, 112, 108)], S, S)["current"]
        q = dict(tf="15m", direction="short", touch_at=0, extreme=112, shift_close=1800)
        for altered, at in [(dict(q, direction="long"), 1800), (q, 1799),
                            (dict(q, extreme=113), 1800)]:
            self.assertFalse(route_geometry(B, e, altered, 105, 113, 90, at)["eligible"])
        self.assertTrue(route_geometry(B, e, q, 105, 113, 90, 1800)["eligible"])

    def test_conservative_entry_must_be_inside_range(self):
        e = episodes(B, [bar(0, 100, 112, 108)], S, S)["current"]
        q = dict(tf="15m", direction="short", touch_at=0, extreme=112, shift_close=1800)
        for entry in (90, 110, 111):
            self.assertFalse(route_geometry(B, e, q, entry, 113, 89, 1800)["eligible"])
        self.assertTrue(route_geometry(B, e, q, 105, 113, 90, 1800)["eligible"])

if __name__ == "__main__":
    unittest.main()
