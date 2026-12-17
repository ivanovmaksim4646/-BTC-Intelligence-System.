import unittest
from src.deviation_timing import review

class Timing(unittest.TestCase):
    def row(self,d,tf='15m'):
        return dict(geometry_status='candidate_geometry_only',decision_at=3600+d,shift_close=3600,
                    shift_tf=tf,direction='short',entry=1,route='test')
    def test_exact_cutoff(self):
        self.assertEqual(review([self.row(1799),self.row(1800)])['counts'],dict(within_m15_window=1,requires_fresh_shift=1))
    def test_h1(self):
        self.assertEqual(review([self.row(3600,'1h')])['counts'],dict(window_unknown=1))
    def test_future(self):
        with self.assertRaises(ValueError):review([self.row(-1)])
    def test_rejected(self):
        self.assertEqual(review([dict(geometry_status='rejected')])['observations'],[])
