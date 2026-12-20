import unittest
from unittest.mock import patch
import datetime as dt
from management35 import advance_policy
def bar(t,o,h,l,c):return dict(t=t,o=o,h=h,l=l,c=c)
def now(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc)
def row(status='pending'):
    return dict(status=status,direction='long',entry=100,stop_loss=90,active_stop_loss=90,take_profit=130,cost_bps=14,quantity_btc=1,risk_usd=10.14,eligible_from=300,last_processed=0,fill_bar=0,management='fta_or_ltf_shift_be_v1',fta=105,be_trigger=None)
class Policies(unittest.TestCase):
    def test_pending_not_cancelled(self):
        r=row()
        with patch('src.forward_paper_journal_v1.opposing_shift',return_value=True):
            r=advance_policy(r,[bar(300,106,108,104,107)],now(600),'fixed')
        self.assertEqual(r['status'],'pending')
        r=advance_policy(r,[bar(600,102,104,99,101)],now(900),'fixed')
        self.assertEqual(r['status'],'open')
    def test_fixed(self):
        r=row('open')
        r=advance_policy(r,[bar(300,106,108,104,107)],now(600),'fixed')
        self.assertEqual(r['active_stop_loss'],90)
        r=advance_policy(r,[bar(600,105,131,102,130)],now(900),'fixed')
        self.assertEqual(r['status'],'win')
    def test_be_next_bar(self):
        r=row('open');r['last_processed']=300
        with patch('management35.opposing_shift',return_value=True):
            r=advance_policy(r,[bar(600,104,110,99,105)],now(900),'opposing_be')
        self.assertEqual(r['status'],'open')
        self.assertEqual(r['active_stop_loss'],100)
        self.assertEqual(r['be_effective_from'],900)
        r=advance_policy(r,[bar(900,103,105,99,100)],now(1200),'opposing_be')
        self.assertEqual(r['status'],'be')
        self.assertLess(r['pnl_usd'],0)
if __name__=='__main__':unittest.main()
