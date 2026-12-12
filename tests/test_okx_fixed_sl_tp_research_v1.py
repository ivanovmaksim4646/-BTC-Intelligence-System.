import unittest
import datetime as dt
from src.okx_fixed_sl_tp_research_v1 import advance

T=1764547200
def row(direction):
    e,s,p=(100,90,130) if direction=="long" else (100,110,70)
    return dict(status="open",direction=direction,entry=e,stop_loss=s,take_profit=p,active_stop_loss=s,quantity_btc=1,risk_usd=10.14,cost_bps=14,fill_bar=T-300,last_processed=T-300)
def bar(t,o,h,l,c):return dict(t=t,o=o,h=h,l=l,c=c)
def now(t):return dt.datetime.fromtimestamp(t+300,dt.timezone.utc)
class FixedTests(unittest.TestCase):
    def test_no_stop_moves_long_short(self):
        for d in ("long","short"):
            r=row(d)
            vals=[(100,108,99,107),(107,109,101,102),(102,119,101,118),(118,120,101,103)] if d=="long" else [(100,101,92,93),(93,99,91,98),(98,99,81,82),(82,99,80,97)]
            for i,v in enumerate(vals):
                t=T+i*300
                r=advance(r,[bar(t,*v)],now(t))
                self.assertEqual(r["status"],"open")
                self.assertEqual(r["active_stop_loss"],r["stop_loss"])
                self.assertFalse(r.get("trail_history"))
    def test_sl_and_tp_both_directions(self):
        for d,stop,target in (("long",(100,101,89,91),(125,131,124,130)),("short",(100,111,99,109),(75,76,69,70))):
            r=row(d)
            a=advance(r,[bar(T,*stop)],now(T))
            b=advance(r,[bar(T,*target)],now(T))
            self.assertEqual(a["exit_reason"],"initial_sl")
            self.assertEqual(b["exit_reason"],"fixed_tp")
            self.assertEqual(a["exit_price"],r["stop_loss"])
            self.assertEqual(b["exit_price"],r["take_profit"])
    def test_same_bar_ambiguous(self):
        self.assertEqual(advance(row("long"),[bar(T,100,131,89,110)],now(T))["status"],"censored_same_bar")
if __name__=="__main__":unittest.main()
