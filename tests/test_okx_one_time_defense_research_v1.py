import unittest
from unittest.mock import patch
from src.okx_one_time_defense_research_v1 import advance, defensive_level
from tests.test_okx_structural_trailing_research_v1 import row, now, T0

class DefenseTests(unittest.TestCase):
    def test_one_move_only_and_next_bar(self):
        t=T0+600
        event=dict(protected_swing_open=T0,new_stop=99.8,planned_net_r=-.04)
        bar=dict(t=t,o=103,h=112,l=95,c=105)
        with patch("src.okx_one_time_defense_research_v1.opposing_shift",return_value=True),patch("src.okx_one_time_defense_research_v1.defensive_level",return_value=event):
            moved=advance(row(),[bar],now(t))
            self.assertEqual(moved["status"],"open")
            self.assertEqual(moved["active_stop_loss"],99.8)
            self.assertEqual(moved["take_profit"],140)
            self.assertEqual(len(moved["trail_history"]),1)
            self.assertEqual(moved["trail_history"][0]["effective_from"],t+300)
            later=[dict(t=t+i*300,o=105,h=112,l=101,c=106) for i in (1,2,3)]
            again=advance(moved,later,now(t+900))
            self.assertEqual(len(again["trail_history"]),1)
    def test_no_trigger_no_move(self):
        t=T0+600
        with patch("src.okx_one_time_defense_research_v1.opposing_shift",return_value=False):
            r=advance(row(),[dict(t=t,o=103,h=112,l=95,c=105)],now(t))
        self.assertEqual(r["active_stop_loss"],90)
    def test_select_older_eligible_pivot(self):
        bars=[dict(t=T0+900)]
        r=row();r["fill_bar"]=T0-3600
        with patch("src.okx_one_time_defense_research_v1.confirmed_pivots",return_value=[dict(pivot_at=T0-900,level=100.1),dict(pivot_at=T0,level=105)]):
            result=defensive_level(r,bars,110,90)
        self.assertEqual(result["protected_swing_open"],T0-900)
    def test_no_valid_structural_stop(self):
        r=row();r["fill_bar"]=T0-3600
        with patch("src.okx_one_time_defense_research_v1.confirmed_pivots",return_value=[dict(pivot_at=T0,level=95)]):
            self.assertIsNone(defensive_level(r,[dict(t=T0+900)],110,90))
if __name__=="__main__":unittest.main()
