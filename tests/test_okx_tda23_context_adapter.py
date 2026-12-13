import unittest
from unittest.mock import patch
from src.okx_tda23_context_adapter import aggressive,current_shift

class ContextTests(unittest.TestCase):
    def test_external_poi(self):
        bounds=dict(low=90,high=110)
        phase=dict(phase="excursion",direction="long",extreme=80,extreme_open=900,sweep_open=0)
        q=dict(direction="long",touch_at=900,extreme=80,shift_close=2700,shift_price=88)
        poi=dict(direction="long",state="active",low=79,high=85,available_at=0)
        b=dict(t=900,l=80,h=85)
        self.assertTrue(aggressive(bounds,phase,q,84,poi,b,2700)["eligible"])
        self.assertFalse(aggressive(bounds,phase,q,84,{**poi,"available_at":900},b,2700)["eligible"])
        self.assertFalse(aggressive(bounds,phase,q,84,{**poi,"high":92},b,2700)["eligible"])
        self.assertFalse(aggressive(bounds,phase,q,92,poi,b,2700)["eligible"])
        self.assertFalse(aggressive(bounds,phase,q,84,{**poi,"state":"unverified"},b,2700)["eligible"])
    def test_frozen_shift_only(self):
        bars=[dict(t=900,c=100)]
        with patch("src.okx_tda23_context_adapter.qm_shifts",return_value=[]):
            self.assertIsNone(current_shift(bars,1800,"long",0))
        with patch("src.okx_tda23_context_adapter.qm_shifts",return_value=[dict(direction="long",head_open=0,head=90,neckline=98,shift_close=1800)]):
            self.assertEqual(current_shift(bars,1800,"long",0)["extreme"],90)
            self.assertIsNone(current_shift(bars,1800,"long",900))
if __name__=="__main__":
    unittest.main()
