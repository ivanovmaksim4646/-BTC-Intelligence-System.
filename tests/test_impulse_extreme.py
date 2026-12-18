import unittest
from src.impulse_extreme_replay import is_extreme
class Extremes(unittest.TestCase):
    def test_lower_high(self):
        bars=[dict(t=i,h=p) for i,p in enumerate([68877,74030,73687.9,73280.9,73100,73526])]
        self.assertTrue(is_extreme(bars,0,1,True))
        self.assertFalse(is_extreme(bars,0,5,True))
    def test_higher_low(self):
        bars=[dict(t=i,l=p) for i,p in enumerate([11,9,10,8])]
        self.assertFalse(is_extreme(bars,0,2,False))
        self.assertTrue(is_extreme(bars,0,3,False))
