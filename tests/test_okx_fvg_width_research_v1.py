import unittest
from unittest.mock import patch
from src import okx_fvg_width_research_v1 as w

class WidthResearchTests(unittest.TestCase):
    def test_exact_inclusive_thresholds_both_kinds_and_directions(self):
        for kind in ("FVG","IFVG"):
            for side in ("long","short"):
                for step,minimum in ((900,30),(3600,100)):
                    z={"kind":kind,"direction":side,"low":47510.2}
                    self.assertFalse(w.allowed({**z,"high":47510.2+minimum-.1},step))
                    self.assertTrue(w.allowed({**z,"high":47510.2+minimum},step))
                    self.assertTrue(w.allowed({**z,"high":47510.2+minimum+.1},step))
    def test_today_micro_gap_and_two_dollar_gap_rejected(self):
        self.assertFalse(w.allowed({"kind":"IFVG","low":47510,"high":47510.2},900))
        self.assertFalse(w.allowed({"kind":"FVG","low":47558,"high":47560},900))
    def test_h4_and_ob_not_changed(self):
        for kind,step in (("FVG",14400),("IFVG",14400),("OB",900),("OB",3600)):
            self.assertTrue(w.allowed({"kind":kind,"low":100,"high":100.2},step))
    def test_wrapper_filters_before_ranking_not_after_admission(self):
        zones=[{"kind":"IFVG","low":100,"high":101},{"kind":"FVG","low":100,"high":130},{"kind":"IFVG","low":100,"high":200}]
        with patch.object(w,"original",return_value=zones) as orig:
            self.assertEqual(w.prior_poi_zones([],900,900,"long"),zones[1:])
            self.assertEqual(w.prior_poi_zones([],3600,3600,"long"),zones[2:])
            orig.assert_called_with([],3600,3600,"long")
            self.assertEqual(w.prior_poi_zones([],14400,14400,"long"),zones)

if __name__=="__main__":unittest.main()
