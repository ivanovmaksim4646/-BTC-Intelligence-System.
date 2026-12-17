import unittest
from src.okx_tda_v18 import local_shift, nearest_fta, deviation_setup

def bar(i,h,l,c):
    return {"t":i*900,"o":c,"h":h,"l":l,"c":c}

class TDACourseTests(unittest.TestCase):
    def setUp(self):
        self.bars=[bar(0,105,101,104),bar(1,110,102,108),bar(2,106,100,103),
                   bar(3,103,98,100),bar(4,106,99,104),bar(5,112,103,111)]

    def test_local_shift_without_qm(self):
        event=local_shift(self.bars,900,3,"long")
        self.assertEqual(event["swing_level"],110)
        self.assertEqual(event["shift_close"],5400)
        self.assertIsNone(local_shift(self.bars[:-1],900,3,"long"))

    def test_invalidated_head(self):
        bars=self.bars[:4]+[bar(4,106,97,104)]+self.bars[5:]
        self.assertIsNone(local_shift(bars,900,3,"long"))

    def test_fta_only_opposing_subordinate_zone(self):
        zones=[{"low":112,"high":114,"direction":"short","kind":"FVG","available_at":1,"active":True},
               {"low":111,"high":112,"direction":"long","kind":"OB","available_at":1,"active":True},
               {"low":111,"high":112,"direction":"short","kind":"OB","available_at":10,"active":True}]
        self.assertEqual(nearest_fta(zones,"long",110,5)["distance"],2)

    def test_deviation_returns_to_range(self):
        event=deviation_setup(self.bars,900,99,120,1800,"long")
        self.assertEqual(event["take_profit"],120)
        self.assertEqual(event["stop_anchor"],98)

if __name__=="__main__":
    unittest.main()
