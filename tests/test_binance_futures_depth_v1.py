import unittest
from src.binance_futures_depth_v1 import parse_event,fresh_sample,report_view,summarize,CLASS,URL
from src.paper_signal_context_v1 import snapshot
from tests.test_paper_signal_context_v1 import preview,context,NOW

def event(t):
    return {"s":"BTCUSDT","e":"depthUpdate","u":123,"E":t,
            "b":[[str(100-i*.01),"2"] for i in range(20)],
            "a":[[str(100.01+i*.01),"1"] for i in range(20)]}
def doc(t):
    return {"classification":CLASS,"status":"verified_sample","source":URL,"sample_count":3,"trade_signal":None,"latest":parse_event(event(t),t)}
class Tests(unittest.TestCase):
    def test_book(self):
        r=parse_event(event(1000),1000)
        self.assertEqual(r["top20_bid_btc"],40)
        self.assertAlmostEqual(r["top20_imbalance"],1/3)
        self.assertIsNone(r["bands_bps"]["100"]["imbalance"])
    def test_stale_and_future(self):
        d=doc(1000)
        self.assertIsNotNone(fresh_sample(d,1000))
        self.assertIsNone(fresh_sample(d,999))
        self.assertIsNone(fresh_sample(d,121001))
        self.assertEqual(report_view(d,901001)["status"],"unavailable_or_stale")
    def test_bad_event(self):
        for r in (dict(event(1000),s="ETHUSDT"),dict(event(1000),b=[]),dict(event(1000),E=-20000)):
            with self.assertRaises(ValueError):parse_event(r,1000)
    def test_context_no_lookahead(self):
        t=int(NOW.timestamp()*1000)
        for offset,expected in ((-1000,"neutral"),(1000,"missing"),(-121000,"missing")):
            s=snapshot(preview(),context(),NOW,binance=doc(t+offset))
            f=next(x for x in s["factors"] if x["name"]=="Binance Futures Book")
            self.assertEqual(f["status"],expected)
            self.assertFalse(f["status"] in ("for","against"))

    def test_window_summary_and_validation(self):
        rows=[parse_event(event(t),t) for t in (1000,5000,10000)]
        w=summarize(rows)
        self.assertEqual(w["span_ms"],9000)
        self.assertEqual(w["sample_count"],3)
        self.assertAlmostEqual(w["median_top20_imbalance"],1/3)
        self.assertEqual(w["bid_heavier_sample_share"],1)
        self.assertEqual(w["max_event_gap_ms"],5000)
        d=dict(doc(10000),first_event_ms=1000,window_summary=w)
        self.assertEqual(fresh_sample(d,10000)["window_summary"],w)
        self.assertIsNone(fresh_sample(d,9999))
        self.assertIsNone(fresh_sample(dict(d,window_summary=dict(w,span_ms=10)),10000))
        self.assertIsNone(fresh_sample(dict(d,sample_count=4),10000))
        self.assertEqual(report_view(d,10000)["sample_count"],3)
    def test_reject_short_window(self):
        rows=[parse_event(event(t),t) for t in (1000,1100,1200)]
        with self.assertRaises(ValueError):summarize(rows)
