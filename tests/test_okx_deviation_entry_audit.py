import unittest
from src.okx_deviation_entry_audit import assess_zone

def bar(i,l,h,c):return dict(t=i*900,l=l,h=h,c=c,o=c)
def event():
    return dict(at=3600,range_tf="4h",bounds=dict(low=90,high=130,confirmed_at=0),
      episode=dict(direction="long",sweep_open=0,extreme_open=0,extreme=85,reclaim_close=1800),
      shift=dict(tf="15m",direction="long",shift_close=2700),
      route=dict(route="CONSERVATIVE_RETEST_PROXY",retest_close=3600))
def zone():
    return dict(low=91,high=93,available_at=2700,formed=900,kind="FVG",direction="long")
def rows():
    return [bar(0,85,91,88),bar(1,88,96,95),bar(2,89.5,100,98),bar(3,96,105,101)]

class Tests(unittest.TestCase):
    def test_m15_window_in_admission(self):
        for delay in (900,1800,23400):
            e=event()
            e["at"]=2700+delay
            hist=rows()+[bar(i,96,105,101) for i in range(4,e["at"]//900)]
            r=assess_zone(e,zone(),hist)
            self.assertEqual("pending_admission_window_elapsed" in r["reasons"],delay>=1800)
            self.assertEqual(r["geometry_status"]=="candidate_geometry_only",delay<1800)
        e["shift"]["tf"]="1h"
        e["shift"]["shift_close"]=3600
        e["route"]["retest_close"]=4500
        self.assertNotIn("pending_admission_window_elapsed",assess_zone(e,dict(zone(),available_at=3600),hist)["reasons"])
    def test_watch_does_not_claim_retest(self):
        e=event();e["route"]=dict(route="CONSERVATIVE_RECLAIM_WAIT_RETEST")
        r=assess_zone(e,zone(),rows())
        self.assertEqual(r["geometry_status"],"watch_only")
        self.assertFalse(r["trade_allowed"])
        e["episode"]["reclaim_close"]=4500
        self.assertIn("reclaim_missing_or_retest_already_seen",assess_zone(e,zone(),rows())["reasons"])
    def test_watch_rejects_touched(self):
        e=event();e["route"]=dict(route="CONSERVATIVE_RECLAIM_WAIT_RETEST")
        self.assertIn("limit_already_touched",assess_zone(e,zone(),rows()[:3]+[bar(3,92,105,101)])["reasons"])
    def test_limit_is_not_shift_close(self):
        r=assess_zone(event(),zone(),rows())
        self.assertEqual(r["geometry_status"],"candidate_geometry_only")
        self.assertEqual(r["entry"],93)
        self.assertEqual(r["decision_close_price"],101)
        self.assertLess(r["stop"],85)
        self.assertGreater(r["rr_net_to_boundary"],2)
        self.assertFalse(r["trade_allowed"])
    def test_future_candle_ignored(self):
        self.assertEqual(assess_zone(event(),zone(),rows()),assess_zone(event(),zone(),rows()+[bar(4,70,200,75)]))
    def test_prior_touch(self):
        self.assertIn("limit_already_touched",assess_zone(event(),zone(),rows()[:3]+[bar(3,92,105,101)])["reasons"])
    def test_no_reclaim(self):
        e=event();e["episode"]["reclaim_close"]=None
        self.assertIn("reclaim_retest_not_confirmed",assess_zone(e,zone(),rows())["reasons"])
    def test_missing_history(self):
        self.assertIn("history_unverified",assess_zone(event(),zone(),rows()[1:])["reasons"])
    def test_future_zone(self):
        self.assertIn("invalid_zone_chronology_or_direction",assess_zone(event(),dict(zone(),available_at=4500),rows())["reasons"])
    def test_wrong_direction(self):
        self.assertIn("invalid_zone_chronology_or_direction",assess_zone(event(),dict(zone(),direction="short"),rows())["reasons"])
    def test_mirror(self):
        e=event();e["episode"].update(direction="short",extreme=135)
        e["shift"]["direction"]="short"
        z=dict(zone(),direction="short",low=127,high=129)
        mirror=[bar(i,220-x["h"],220-x["l"],220-x["c"]) for i,x in enumerate(rows())]
        r=assess_zone(e,z,mirror);self.assertEqual(r["geometry_status"],"candidate_geometry_only");self.assertGreater(r["stop"],135)
    def test_aggressive_no_reclaim_and_external_poi(self):
        e=event(); e["episode"]["reclaim_close"]=None;e["route"]["route"]="AGGRESSIVE_POI_PROXY"
        z=dict(zone(),low=86,high=87)
        self.assertIn("external_poi_missing",assess_zone(e,z,rows())["reasons"])
        e["external_poi_candidates"]=[{"kind":"OB"}]
        hist=[bar(0,85,88,86),bar(1,86,89,88),bar(2,87,89,88),bar(3,88,89,88.9)]
        self.assertEqual(assess_zone(e,z,hist)["geometry_status"],"candidate_geometry_only")
    def test_btc_width_only(self):
        self.assertIn("btc_minimum_fvg_width",assess_zone(event(),zone(),rows(),btc=True)["reasons"])
    def test_target_already_reached(self):
        self.assertIn("boundary_target_already_reached",assess_zone(event(),zone(),rows()[:3]+[bar(3,96,130,101)])["reasons"])

if __name__=="__main__":unittest.main()
