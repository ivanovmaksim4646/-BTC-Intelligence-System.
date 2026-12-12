import unittest
from src.okx_tda20_recognition import shift_at,zone_state

def bar(i,h,l,c):return dict(t=i*900,o=c,h=h,l=l,c=c)
class Tests(unittest.TestCase):
    def test_local_shift_without_qm(self):
        bars=[bar(i,*x) for i,x in enumerate([(10,8,9),(15,10,12),(12,9,10),(11,6,8),(13,8,12),(16,10,16)])]
        q=shift_at(bars,3,"long",1)
        self.assertEqual(q["swing_level"],15)
        self.assertEqual(q["shift_close"],5400)
        self.assertIsNone(shift_at(bars[:-1],3,"long",1))
        bars[4]["l"]=5
        self.assertIsNone(shift_at(bars,3,"long",1))
    def test_not_reuse_already_broken_level(self):
        bars=[bar(i,*x) for i,x in enumerate([(10,8,9),(15,10,12),(12,9,10),(16,6,16),(17,8,17)])]
        self.assertIsNone(shift_at(bars,3,"long",1))
    def test_ordinary_fvg_vs_ifvg(self):
        frames={tf:{"bars":[]} for tf in ("15m","1h","4h","1d")}
        frames["15m"]["bars"]=[bar(0,110,99,105)]
        z=dict(tf="15m",available_at=0,direction="long",low=100,high=110,kind="FVG")
        self.assertEqual(zone_state(z,frames,900),"full_fill")
        self.assertEqual(zone_state(dict(z,kind="IFVG"),frames,900),"active")
if __name__=="__main__":unittest.main()
