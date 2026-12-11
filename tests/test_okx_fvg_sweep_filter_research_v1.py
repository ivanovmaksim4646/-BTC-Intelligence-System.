import unittest
from src import okx_fvg_sweep_filter_research_v1 as m

def candles():
    # Confirm pivot 110 at i=2 with two right candles, sweep at i=6,
    # bearish displacement at i=7, FVG confirmed at i=8.
    values=[(103,105,101,104),(104,107,102,105),(106,110,104,107),
            (105,108,103,106),(105,107,102,104),(104,106,101,105),
            (106,112,104,108),(108,109,96,98),(98,100,94,96)]
    return [dict(t=i*900,o=o,h=h,l=l,c=c) for i,(o,h,l,c) in enumerate(values)]

def plan(bars,side="short"):
    a,c=bars[-3],bars[-1]
    return {"direction":side,"status":"paper_candidate","htf":"15m","poi_kind":"FVG",
        "poi_formed":c["t"],"poi_available_at":c["t"]+900,
        "poi_low":c["h"] if side=="short" else a["h"],"poi_high":a["l"] if side=="short" else c["l"]}

class SweepFilterTests(unittest.TestCase):
    def test_short_sweep_and_causal_prefix(self):
        bars=candles();p=plan(bars);close=8100
        e=m.sweep_evidence(bars,900,p,close)
        self.assertIsNotNone(e)
        self.assertEqual(e["liquidity_level"],110)
        self.assertEqual(e["sweep_open"],5400)
        self.assertEqual(e,m.sweep_evidence(bars+[dict(t=8100,o=96,h=200,l=80,c=190)],900,p,close))
        self.assertIsNone(m.sweep_evidence(bars,900,p,close-1))

    def test_long_mirror(self):
        bars=[dict(t=b["t"],o=220-b["o"],h=220-b["l"],l=220-b["h"],c=220-b["c"]) for b in candles()]
        self.assertIsNotNone(m.sweep_evidence(bars,900,plan(bars,"long"),8100))

    def test_no_sweep_and_consumed_liquidity(self):
        bars=candles();p=plan(bars)
        bars[6]["h"]=109
        self.assertIsNone(m.sweep_evidence(bars,900,p,8100))
        bars=candles();bars[5]["h"]=111;bars[5]["c"]=110.5
        self.assertIsNone(m.sweep_evidence(bars,900,plan(bars),8100))

    def test_wick_only_displacement_is_not_accepted(self):
        bars=candles();bars[7]["c"]=105
        self.assertIsNone(m.sweep_evidence(bars,900,plan(bars),8100))

    def test_no_future_or_inexact_geometry(self):
        bars=candles();p=plan(bars)
        self.assertIsNone(m.sweep_evidence(bars,900,{**p,"poi_low":99},8100))
        self.assertIsNone(m.sweep_evidence(bars[:-1],900,p,8100))

    def test_ifvg_ob_and_withheld_unchanged(self):
        bars=candles();p=plan(bars);bars[6]["h"]=109
        other=[{**p,"poi_kind":"IFVG"},{**p,"poi_kind":"OB"},{**p,"status":"withheld","reason":"net_rr_below_two"}]
        allowed,rejected=m.filter_plans([p,*other],{"timeframes":{"15m":{"bars":bars}}},8100)
        self.assertEqual(allowed[1:],other)
        self.assertEqual(rejected[0]["reason"],"fvg_without_formation_sweep")
        self.assertEqual(p["status"],"paper_candidate")
        self.assertEqual(len(rejected),1)

    def test_valid_fvg_keeps_risk_parameters(self):
        bars=candles();p={**plan(bars),"entry":100,"stop_loss":113,"take_profit":65}
        a,r=m.filter_plans([p],{"timeframes":{"15m":{"bars":bars}}},8100)
        self.assertFalse(r)
        self.assertEqual({k:v for k,v in a[0].items() if k!="fvg_sweep_evidence"},p)
        self.assertEqual(a[0]["fvg_sweep_evidence"]["tf"],"15m")

if __name__=="__main__":
    unittest.main()
