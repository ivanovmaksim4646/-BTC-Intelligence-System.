import unittest
from src.okx_market_context_v1 import external_break_context, report_structure

class AdvisoryStructureReplay(unittest.TestCase):
    def test_wick_and_prefix(self):
        prices=[10,11,15,12,11,12,14,16,13,17]
        bars=[dict(t=i*60,o=p,h=p+1,l=p-1,c=p) for i,p in enumerate(prices)]
        bars[7].update(h=20,c=14)
        self.assertIsNone(external_break_context(bars[:8],2)["last_break"])
        event=external_break_context(bars,2)["last_break"]
        self.assertEqual(event["direction"],"long")
        self.assertEqual(event["level"],16)
        self.assertEqual(event["bar_t"],540)
    def test_report_empty(self):
        result=report_structure([],60)
        self.assertIsNone(result["report_bias"]["direction"])
        self.assertIsNone(result["report_bias"]["confirmed_trend"])

    def test_local_break_age_and_direction(self):
        prices=[10,11,15,12,11,12,14,17,13,12,11,12,13]
        bars=[dict(t=i*60,o=p,h=p+1,l=p-1,c=p) for i,p in enumerate(prices)]
        result=report_structure(bars,60)
        local=result["internal"]["last_body_break"]
        self.assertIsNotNone(local)
        self.assertEqual(result["report_bias"]["local_break_age_bars"],(bars[-1]["t"]+60-local["close_t"])//60)
        self.assertEqual(result["report_bias"]["local_direction"],None if result["internal"]["swing_state"]=="range_or_mixed" else result["internal"]["swing_state"])
