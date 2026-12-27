import unittest
from expansion37 import qm_events,depth_ok
from src.okx_m15_structural_gate import qm_shifts
from replan39 import Context
class ExpansionTests(unittest.TestCase):
    def test_existing_qm_parity_and_prefix(self):
        import random
        rng=random.Random(37)
        def fixture(step):
            price=1000.;out=[]
            for i in range(1200):
                close=price+rng.uniform(-15,15);out.append(dict(t=i*step,o=price,c=close,h=max(price,close)+rng.uniform(0,5),l=min(price,close)-rng.uniform(0,5)));price=close
            return out
        bars=fixture(900)
        self.assertEqual(list(qm_events(bars,900)),qm_shifts(bars))
        bars=fixture(300)
        full=list(qm_events(bars))
        for n in (300,601,899):
            self.assertEqual(list(qm_events(bars[:n])),[q for q in full if q['shift_close']<=bars[n-1]['t']+300])
    def test_depth_repeat_and_full_fill(self):
        class Fake:
            def __init__(self,lows):self.lows=lows
            def between(self,tf,a,close):
                return [dict(t=i*300,l=x,h=x+3,c=x+2) for i,x in enumerate(self.lows)]
        z=dict(kind='FVG',available_at=0,low=10,high=20)
        q=dict(direction='long',head_open=600)
        self.assertTrue(depth_ok(Fake([16,21,14]),z,q,900))
        self.assertFalse(depth_ok(Fake([14,21,16]),z,q,900))
        self.assertFalse(depth_ok(Fake([14,21,10]),z,q,900))
        self.assertFalse(depth_ok(Fake([14,21]),z,q,900))
if __name__=='__main__':unittest.main()
