import unittest
from src.okx_ws_four_hour import Capture,audit
from src.okx_flow_reconcile import M5,INSTRUMENTS
class FourHourTests(unittest.TestCase):
    def test_duplicates(self):
        c=Capture(M5);r=dict(instId=INSTRUMENTS[0],ts=M5,side="buy",sz="2",tradeId="x")
        c.add(r);c.add(r)
        self.assertEqual(next(c.observations(M5))["observed_buy_native"],"2")
        with self.assertRaises(ValueError):c.add(dict(r,sz="3"))
    def test_gap_and_disconnect(self):
        rows=[dict(instrument=i,start_ms=k*M5,end_ms=(k+1)*M5,volume_reconciled=True,delta_btc_reconciled="1",volume_btc_reconciled="2") for i in INSTRUMENTS for k in range(48)]
        self.assertTrue(audit(rows,0,48)["full_four_hour_volume_reconciled"])
        self.assertFalse(audit(rows[:-1],0,48)["full_four_hour_volume_reconciled"])
        self.assertFalse(audit(rows,0,48,True)["full_four_hour_volume_reconciled"])
