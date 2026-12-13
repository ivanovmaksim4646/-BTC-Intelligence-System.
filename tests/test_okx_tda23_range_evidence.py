import unittest
from unittest.mock import patch
from src.okx_tda23_range_evidence import range_state, deviation_evidence, structure, fib_range

def b(t,l,h,c):
    return dict(t=t,l=l,h=h,c=c,o=c)

class RangeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.bounds = dict(low=90,high=110,confirmed_at=0)

    def test_outside_close_does_not_destroy_range(self):
        bars=[b(0,87,105,89),b(900,86,103,88),b(1800,88,105,100)]
        self.assertEqual(range_state(self.bounds,bars,900,900)["phase"],"excursion")
        phase=range_state(self.bounds,bars,900,2700)
        self.assertEqual(phase["phase"],"reclaimed")
        self.assertEqual(phase["extreme"],86)
        self.assertEqual(phase["extreme_open"],900)
        self.assertEqual(phase["reclaim_close"],2700)

    def test_both_edges_no_fabricated_order(self):
        self.assertEqual(range_state(self.bounds,[b(0,85,115,100)],900,900)["phase"],"both_edges_swept")

    def test_history_gap(self):
        self.assertEqual(range_state(self.bounds,[b(900,92,108,100)],900,1800)["phase"],"history_unverified")

    def test_future_candle_not_used(self):
        bars=[b(0,92,108,100),b(900,85,105,100)]
        self.assertEqual(range_state(self.bounds,bars,900,900)["phase"],"inside_unswept")

    def test_shift_and_risk_anchor(self):
        bars=[b(0,87,105,89),b(900,86,103,88),b(1800,88,105,100)]
        phase=range_state(self.bounds,bars,900,2700)
        q=dict(direction="long",touch_at=900,shift_close=2700,extreme=86)
        result=deviation_evidence(self.bounds,phase,q,98,2700)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["target_boundary"],110)
        self.assertEqual(result["structural_stop_anchor"],86)
        self.assertFalse(deviation_evidence(self.bounds,phase,{**q,"extreme":87},98,2700)["eligible"])
        self.assertFalse(deviation_evidence(self.bounds,phase,q,88,2700)["eligible"])

    def test_mixed_swings_not_automatically_range(self):
        with patch("src.okx_tda23_range_evidence.confirmed_pivots",side_effect=[
            [{"level":100},{"level":110}], [{"level":90},{"level":85}]]):
            self.assertEqual(structure([],900,900)["phase"],"mixed")

    def test_fibonacci_first_opposite_and_midpoint_confirmation(self):
        seq=[b(0,90,100,95),b(900,88,101,95),b(1800,91,100,96),
             b(2700,91,120,112),b(3600,110,115,113),b(4500,103,113,109),
             b(5400,108,119,114),b(6300,108,116,110),b(7200,105,115,109)]
        highs=[dict(level=100,pivot_at=0,confirmed_at=900),
               dict(level=120,pivot_at=2700,confirmed_at=4500)]
        lows=[dict(level=88,pivot_at=900,confirmed_at=1800),
              dict(level=103,pivot_at=4500,confirmed_at=6300)]
        with patch("src.okx_tda23_range_evidence.confirmed_pivots",side_effect=[highs,lows]):
            r=fib_range(seq,900,8100)
        self.assertEqual((r["low"],r["high"],r["mid"]),(103,120,111.5))
        self.assertEqual(r["first_opposite"],4500)
        self.assertEqual(r["confirmed_at"],7200)

if __name__=="__main__":
    unittest.main()
