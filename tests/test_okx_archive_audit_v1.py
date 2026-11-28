import datetime as dt,io,unittest
from decimal import Decimal
from src.okx_archive_audit_v1 import aggregate_archive,compare,archive_day
class ArchiveAuditTests(unittest.TestCase):
    def test_exact_native_and_conflict(self):
        raw="instrument_name,trade_id,side,price,size,created_time\nBTC-USDT,1,buy,100,2,1\nBTC-USDT,2,sell,100,1,2\n"
        b,n,g=aggregate_archive(io.StringIO(raw),"BTC-USDT",0,300000)
        a=compare(b,{0:Decimal(3)},{("BTC-USDT",0):{"observed_buy_native":"2","observed_sell_native":"1"}},"BTC-USDT",0,300000)
        self.assertEqual(a["daily_native_cvd"],"1")
        self.assertEqual(a["live_matching"],1)
        self.assertIsNone(compare(b,{0:Decimal(4)},{},"BTC-USDT",0,300000)["daily_native_cvd"])
        with self.assertRaises(ValueError):aggregate_archive(io.StringIO(raw.replace(",2,sell",",1,sell")),"BTC-USDT",0,300000)
    def test_archive_day(self):
        self.assertEqual(str(archive_day(dt.datetime(2026,11,28,17,tzinfo=dt.timezone.utc))),"2026-11-26")
