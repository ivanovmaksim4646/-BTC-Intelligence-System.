import unittest
from market34 import geometry_ok,executable
from src.okx_deviation_entry_audit import WATCH
from src.alternating_edge import sequence

class CourseGate(unittest.TestCase):
    def test_range_sequence(self):
        for step in (3600,14400,86400,604800):
            b=dict(low=100,high=200,impulse_direction='short',first_opposite=0,confirmed_at=step)
            rows=[dict(t=step,l=120,h=205)]
            self.assertEqual(sequence(b,step,rows,step,'short'),'wait_long')
            rows=[dict(t=step,l=95,h=120),dict(t=step+900,l=180,h=205)]
            self.assertEqual(sequence(b,step,rows,step+900,'short'),'ok')
            b['impulse_direction']='long'
            rows=[dict(t=step,l=95,h=120)]
            self.assertEqual(sequence(b,step,rows,step,'long'),'wait_short')
    def test_mirror(self):
        for args in [('long',100,200,110,95,200,WATCH),('short',100,200,190,205,100,WATCH),
                     ('long',100,200,98,95,200,'AGGRESSIVE_POI_PROXY'),('short',100,200,202,205,100,'AGGRESSIVE_POI_PROXY')]:
            self.assertTrue(geometry_ok(*args))
        for args in [('long',100,200,160,95,200,WATCH),('short',100,200,140,205,100,WATCH),('short',100,200,190,205,120,WATCH),('short',100,200,200,205,100,WATCH),('long',100,200,98,95,200,WATCH)]:
            self.assertFalse(geometry_ok(*args))
    def make(self):
        return dict(entry_close_utc=900,direction='long',range_bounds=[100,200],market_route=WATCH,stop_loss=95,take_profit=200,fta=145,cost_bps=14)
    def test_actual_market(self):
        p=self.make(); prior=dict(t=900,l=108,h=114)
        r,why=executable(p,prior,dict(t=1200,o=112))
        self.assertEqual(why,'ok');self.assertEqual(r['entry'],112)
        self.assertNotEqual(p.get('entry'),112)
        self.assertEqual(executable(p,prior,dict(t=900,o=112))[1],'gap')
        self.assertEqual(executable(p,dict(prior,l=94),dict(t=1200,o=112))[1],'invalidated_during_latency')
        self.assertEqual(executable(p,prior,dict(t=1200,o=147))[1],'fta_at_open')
        self.assertEqual(executable(dict(p,fta=199),prior,dict(t=1200,o=140))[1],'net_rr_at_open')
        self.assertEqual(executable(p,prior,dict(t=1200,o=155))[1],'wrong_edge_at_open')
    def test_no_future_hl_leak(self):
        p=self.make();prior=dict(t=900,l=108,h=114)
        self.assertEqual(executable(p,prior,dict(t=1200,o=112,h=1000,l=1)),executable(p,prior,dict(t=1200,o=112,h=113,l=111)))
if __name__=='__main__':unittest.main()
