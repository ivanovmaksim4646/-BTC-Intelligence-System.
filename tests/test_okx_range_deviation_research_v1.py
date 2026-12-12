import unittest
from unittest.mock import patch
from src.okx_range_deviation_research_v1 import inside_bounds,aggregate,range_plan,deviation_events,fib_bounds,H4,M15,inside_liquidity,qualified_inside_bounds

def bar(t,l,h,c,o=None):return dict(t=t,l=l,h=h,c=c,o=c if o is None else o)
class RangeTests(unittest.TestCase):
    def test_inside_child_and_expiry(self):
        a,b=bar(0,90,120,110),bar(H4,95,115,105)
        r=inside_bounds([a,b],H4,"IB_H4")
        self.assertEqual((r["low"],r["high"],r["confirmed_at"]),(95,115,2*H4))
        self.assertIsNone(inside_bounds([a,b,bar(2*H4,108,122,121)],H4,"IB_H4"))
    def test_aggregate_requires_full_period(self):
        bars=[bar(i*H4,90+i,120+i,110) for i in range(6)]
        self.assertEqual(len(aggregate(bars,86400)),1)
        self.assertEqual(aggregate(bars,86400)[0]["h"],125)
        self.assertEqual(aggregate(bars[1:],86400),[])
    def test_fib_confirmed_midpoint(self):
        vals=[(115,130,124),(114,128,120),(110,126,118),(105,123,110),(109,129,120),(113,140,130),(110,130,115),(99,120,102),(90,110,95),(94,112,105),(98,116,112),(99,120,115),(100,115,108),(104,113,110),(105,116,112)]
        bars=[bar(i*H4,*v) for i,v in enumerate(vals)]
        r=fib_bounds(bars)
        self.assertIsNotNone(r)
        self.assertEqual((r["low"],r["mid"],r["high"]),(90,105,120))
        self.assertGreaterEqual(r["confirmed_at"],14*H4)
    def test_range_target_and_costs(self):
        r={"low":100,"high":150}
        with patch("src.okx_range_deviation_research_v1.structural_plan",return_value={"reason":"no_verified_target"}):
            plan=range_plan(r,{},"long",105,95,{},0)
            self.assertEqual(plan["status"],"paper_candidate")
            self.assertEqual(plan["take_profit"],150)
            self.assertLess(plan["stop_loss"],95)
            self.assertEqual(range_plan(r,{},"long",99,95,{},0)["status"],"withheld")
    def test_inside_liquidity_near_and_far(self):
        r=dict(low=100,high=110,mother_open=H4,anchor_open=2*H4,confirmed_at=3*H4)
        bars=[bar(0,98,108,105),bar(H4,99,112,106),bar(2*H4,100,110,105)]
        with patch("src.okx_range_deviation_research_v1.major_levels",return_value=[dict(level=118,side="high",kind="PD1H",available_at=0)]):
            self.assertEqual(inside_liquidity(r,bars)["relation"],"before")
        with patch("src.okx_range_deviation_research_v1.major_levels",return_value=[dict(level=140,side="high",kind="PD1H",available_at=0)]):
            self.assertIsNone(inside_liquidity(r,bars))
    def test_inside_after_break_and_no_stale_sweep(self):
        r=dict(low=100,high=110,mother_open=H4,anchor_open=2*H4,confirmed_at=3*H4)
        bars=[bar(0,98,108,105),bar(H4,99,116,115),bar(2*H4,100,110,105)]
        lvl=dict(level=113,side="high",kind="PD1H",available_at=0)
        with patch("src.okx_range_deviation_research_v1.major_levels",return_value=[lvl]):
            self.assertEqual(inside_liquidity(r,bars)["relation"],"after_break")
            bars[0]=bar(0,98,114,105)
            self.assertIsNone(inside_liquidity(r,bars))
    def test_unqualified_inside_not_admitted(self):
        bars=[bar(0,90,120,110),bar(H4,95,115,105)]
        with patch("src.okx_range_deviation_research_v1.major_levels",return_value=[]):
            self.assertIsNone(qualified_inside_bounds(bars,H4,"IB_H4",bars))
    def test_no_sweep_before_confirm(self):
        r={"low":100,"high":150,"confirmed_at":10*M15}
        bars=[bar(i*M15,95,120,110) for i in range(5)]
        self.assertEqual(deviation_events(bars,r,5*M15),[])
if __name__=="__main__":unittest.main()
