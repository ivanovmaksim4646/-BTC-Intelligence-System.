import datetime as dt
import unittest
from unittest.mock import patch
from src.okx_structural_trailing_research_v1 import continuation,advance

T0=1764547200
def fixture(direction="long",wick=False):
    vals=[(100,104,97,102),(102,106,99,104),(104,110,103,108),
          (108,109,104,105),(105,107,102,104),(104,105,100,102),
          (102,106,101,105),(105,108,103,107),(107,113,106,109 if wick else 112)]
    if direction=="short":vals=[(220-o,220-l,220-h,220-c) for o,h,l,c in vals]
    return [dict(t=T0+i*900,o=o,h=h,l=l,c=c) for i,(o,h,l,c) in enumerate(vals)]

def now(t):
    return dt.datetime.fromtimestamp(t+300,dt.timezone.utc)

def row(direction="long"):
    e,s,p=(100,90,140) if direction=="long" else (120,130,80)
    return dict(status="open",direction=direction,entry=e,stop_loss=s,take_profit=p,active_stop_loss=s,
                quantity_btc=1,risk_usd=10+e*14/10000,cost_bps=14,fill_bar=T0-600,last_processed=T0+300)

class Tests(unittest.TestCase):
    def test_long_and_short_continuation(self):
        for d in ("long","short"):
            e=continuation(fixture(d),d,T0-600)
            self.assertIsNotNone(e)
            self.assertEqual(e["protected_level"],100 if d=="long" else 120)
            self.assertEqual(e["broken_swing_open"],T0+1800)
            self.assertEqual(e["protected_swing_open"],T0+4500)
    def test_wick_does_not_move_stop(self):
        for d in ("long","short"):
            self.assertIsNone(continuation(fixture(d,True),d,T0-600))
    def test_no_premature_confirmation(self):
        self.assertIsNone(continuation(fixture()[:-1],"long",T0-600))
    def test_no_pre_fill_structure(self):
        self.assertIsNone(continuation(fixture(),"long",T0+1800))
    def test_not_repeated_or_regressive_level(self):
        self.assertIsNone(continuation(fixture(),"long",T0-600,110))
    def test_stop_applies_next_bar_and_fixed_tp(self):
        r=row();t=T0+600
        event=dict(break_level=110,protected_level=105,broken_swing_open=T0,protected_swing_open=T0+300,confirmed_close=t+300)
        b=dict(t=t,o=103,h=112,l=95,c=111)
        with patch("src.okx_structural_trailing_research_v1.continuation",return_value=event):
            moved=advance(r,[b],now(t))
        self.assertEqual(moved["status"],"open")
        self.assertEqual(moved["take_profit"],140)
        self.assertAlmostEqual(moved["active_stop_loss"],105*.9997)
        b=dict(t=t+300,o=110,h=111,l=104,c=106)
        closed=advance(moved,[b],now(t+300))
        self.assertEqual(closed["status"],"win")
        self.assertEqual(closed["exit_reason"],"trailing_sl")
        self.assertGreater(closed["r_multiple"],0)
    def test_initial_stop_first_and_no_early_exit(self):
        r=row();t=T0+600
        event=dict(break_level=110,protected_level=105,broken_swing_open=T0,protected_swing_open=T0+300,confirmed_close=t+300)
        with patch("src.okx_structural_trailing_research_v1.continuation",return_value=event):
            closed=advance(r,[dict(t=t,o=103,h=112,l=89,c=111)],now(t))
        self.assertEqual(closed["exit_reason"],"initial_sl")
        with patch("src.okx_structural_trailing_research_v1.continuation",return_value=None):
            active=advance(r,[dict(t=t,o=110,h=112,l=98,c=99)],now(t))
        self.assertEqual(active["status"],"open")
        self.assertEqual(active["active_stop_loss"],90)
    def test_stop_never_widens(self):
        r=row();r["active_stop_loss"]=105;t=T0+600
        event=dict(break_level=110,protected_level=100,broken_swing_open=T0,protected_swing_open=T0+300,confirmed_close=t+300)
        with patch("src.okx_structural_trailing_research_v1.continuation",return_value=event):
            active=advance(r,[dict(t=t,o=110,h=112,l=106,c=111)],now(t))
        self.assertEqual(active["active_stop_loss"],105)
    def test_fixed_target_realized(self):
        r=row();t=T0+600
        closed=advance(r,[dict(t=t,o=139,h=141,l=138,c=140)],now(t))
        self.assertEqual(closed["exit_price"],140)
        self.assertEqual(closed["exit_reason"],"fixed_tp")
if __name__=="__main__":unittest.main()
