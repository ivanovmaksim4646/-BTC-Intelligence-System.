import unittest
from src.okx_tda_v19 import local_shift, nearest, barrier_gate, daily_bars, active, qualified_ob

def b(t,h,l,c):return dict(t=t,o=c,h=h,l=l,c=c)
class TestTDA19(unittest.TestCase):
    def test_confirmed_pivot_and_shift(self):
        bars=[b(i*900,h,l,c) for i,(h,l,c) in enumerate([(10,8,9),(11,8,10),(15,10,12),(12,9,10),(11,8,9),(10,6,8),(13,8,12),(16,10,16)])]
        q=local_shift(bars,900,5,"long")
        self.assertEqual(q["swing_level"],15)
        self.assertEqual(q["extreme"],6)
        self.assertEqual(q["shift_close"],7200)
        bars[6]["l"]=5
        self.assertIsNone(local_shift(bars,900,5,"long"))
    def test_barriers(self):
        z={"direction":"short","kind":"IFVG","low":101,"high":103,"available_at":0,"tf":"15m","active":True}
        self.assertEqual(nearest([z],"long",100,1)["distance"],1)
        self.assertFalse(barrier_gate([z],"long",100,95,120,1)[0])
        self.assertTrue(barrier_gate([z],"long",95,90,120,1)[0])
        self.assertFalse(barrier_gate([z],"long",102,95,120,1)[0])
        self.assertTrue(barrier_gate([z],"long",95,90,100,1)[0])
        self.assertFalse(active(z,[b(0,103,99,102)],900,900))
    def test_daily_no_partial(self):
        bars=[b(i*14400,100+i,90-i,95) for i in range(7)]
        d=daily_bars(bars)
        self.assertEqual(len(d),1)
        self.assertEqual((d[0]["h"],d[0]["l"]),(105,85))
    def test_ob_no_factor(self):
        bars=[b(i*900,110,100,105) for i in range(9)]
        z={"direction":"long","formed":6*900,"kind":"OB","low":100,"high":110}
        self.assertIsNone(qualified_ob(z,bars,900))

if __name__=="__main__":unittest.main()
