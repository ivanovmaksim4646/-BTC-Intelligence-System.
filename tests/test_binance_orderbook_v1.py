import unittest
from urllib.error import HTTPError
from src.binance_orderbook_v1 import parse_book, collect, report_context

def sample():
    return {"lastUpdateId":123,"E":1000,
            "bids":[["99.99","2"],["98","3"]],
            "asks":[["100.01","1"],["102","4"]]}

class BookTests(unittest.TestCase):
    def test_depth_and_units(self):
        r=parse_book(sample(),"futures",900,1100)
        self.assertAlmostEqual(r["bands_bps"]["10"]["imbalance"],1/3)
        self.assertEqual(r["largest_bid_levels"][0]["notional_usdt"],294)
    def test_partial_coverage(self):
        p=sample();p["bids"]=p["bids"][:1]
        r=parse_book(p,"spot",900,1100)
        self.assertFalse(r["bands_bps"]["100"]["complete"])
        self.assertIsNone(r["bands_bps"]["100"]["imbalance"])
        self.assertIsNone(r["exchange_event_ms"])
    def test_bad_books(self):
        for field,value in [("bids",[["101","1"]]),("asks",[["100.01","nan"]]),
                            ("bids",[["98","1"],["99","1"]]),("lastUpdateId",0)]:
            p=sample();p[field]=value
            with self.assertRaises(ValueError):parse_book(p,"spot",900,1100)
    def test_stale_futures(self):
        with self.assertRaises(ValueError):parse_book(sample(),"futures",20000,21000)
    def test_report_context_is_compact_spot_only(self):
        calls=[]
        def fetch(market):
            calls.append(market)
            return parse_book(sample(),market,900,1100)
        r=report_context(fetch)
        self.assertEqual(calls,["spot"])
        self.assertEqual(r["markets"]["futures"]["status"],"not_enabled")
        self.assertNotIn("bids",r["markets"]["spot"])
        self.assertNotIn("asks",r["markets"]["spot"])
        self.assertEqual(r["markets"]["spot"]["bands_bps"]["10"]["complete"],True)
        self.assertIsNone(r["trade_signal"])
    def test_independent_failure(self):
        def fetch(market):
            if market=="futures":raise HTTPError("https://fapi.binance.com",451,"restricted",{},None)
            return parse_book(sample(),market,900,1100)
        r=collect(fetch)
        self.assertEqual(r["markets"]["futures"]["http_status"],451)
        self.assertEqual(r["markets"]["spot"]["status"],"verified_snapshot")
        self.assertIsNone(r["trade_signal"])

if __name__=="__main__":unittest.main()
