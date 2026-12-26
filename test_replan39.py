import unittest
from unittest.mock import patch
from replan39 import strict_inside,mother_event,momentum,rr,valid_geometry,Context
from test_study36 import bar
def candle(t,o,h,l,c):return dict(t=t,o=o,h=h,l=l,c=c)
class TestReview(unittest.TestCase):
 def test_inside_and_sweep(self):
    a=candle(0,100,110,90,105)
    self.assertTrue(strict_inside(a,candle(86400,102,109,91,104)))
    self.assertEqual(mother_event(a,candle(86400,102,109,80,95)),'lower_sweep_reclaim')
    self.assertEqual(mother_event(a,candle(86400,102,120,80,95)),'both_edges_ambiguous')
 def test_momentum_no_absorption(self):
    seq=[candle(i*300,100,102,98,100) for i in range(24)]
    self.assertIsNone(momentum(seq)['absorption'])
    self.assertEqual(momentum(seq)['efficiency'],0)
 def test_cost_gate(self):
    self.assertLess(rr(10000,9900,10200),2)
    self.assertTrue(valid_geometry('short',10000,10100,9700))
    self.assertFalse(valid_geometry('short',10000,9900,9700))
 def test_closed_prefix(self):
    h={tf:[candle(i*step,100,105,95,100) for i in range(30)] for tf,step in [('5m',300),('15m',900),('1h',3600),('4h',14400)]}
    c=Context(h)
    self.assertEqual(len(c.prefix('1h',3599,100)),0)
    self.assertEqual(len(c.prefix('1h',3600,100)),1)
    self.assertEqual(c.between('5m',0,599),h['5m'][:1])
 def test_zone_not_available_before_close(self):
    h={tf:[candle(i*step,100,105,95,100) for i in range(30)] for tf,step in [('5m',300),('15m',900),('1h',3600),('4h',14400)]}
    c=Context(h)
    self.assertIsNone(c.nearest(300,'short',90,110,0))
if __name__=='__main__':unittest.main()
