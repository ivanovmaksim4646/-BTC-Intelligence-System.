import datetime as dt
import unittest
from unittest.mock import patch
from src import okx_structural_target_research_v1 as t

class TargetResearchTests(unittest.TestCase):
    def test_nearest_poi_beats_more_distant_liquidity_both_sides(self):
        for direction,entry,head,z,liquidity,expected in (
            ("long",100,90,{"direction":"short","low":115,"high":118,"kind":"FVG"},[150],115),
            ("short",100,110,{"direction":"long","low":82,"high":85,"kind":"IFVG"},[50],85)):
            r=t.nearest_plan(direction,entry,head,[z],liquidity,separate_fta=True)
            self.assertEqual(r["take_profit"],expected)
            self.assertEqual(r["status"],"withheld")
            self.assertEqual(r["reason"],"net_rr_below_two")
    def test_liquidity_can_win_and_poi_alone_can_be_target(self):
        z={"direction":"short","low":140,"high":145,"kind":"FVG"}
        self.assertEqual(t.nearest_plan("long",100,90,[z],[130])["take_profit"],130)
        r=t.nearest_plan("long",100,90,[z],[])
        self.assertEqual(r["take_profit"],140)
        self.assertEqual(r["status"],"paper_candidate")
    def row(self):
        return {"status":"open","target_policy":"adaptive","direction":"long","entry":100,
                "stop_loss":90,"active_stop_loss":90,"take_profit":120,"cost_bps":14,
                "quantity_btc":1,"risk_usd":10.14,"last_processed":11100,"fill_bar":10800,
                "target_candidates":[{"price":120,"acceptance":121,"kind":"opposing_FVG"},
                                     {"price":150,"acceptance":150,"kind":"unswept_liquidity"}],
                "target_index":0,"checkpoint_history":[],"extension_count":0}
    def bars(self):
        return [{"t":i,"o":110,"h":111,"l":109,"c":110} for i in range(0,11400,300)]+[
            {"t":11400,"o":119,"h":123,"l":118,"c":122}]
    def clock(self,close):return dt.datetime.fromtimestamp(close,dt.timezone.utc)
    def test_extension_only_on_closed_break_and_untouched_target(self):
        with patch.object(t,"fresh_structure_break",side_effect=lambda bars,tf:{"kind":"bullish_bos_candidate"} if tf=="15m" else None),patch.object(t,"confirmed_pivots",return_value=[{"pivot_at":10800,"level":112}]):
            r=t.advance(self.row(),self.bars(),self.clock(11700))
        self.assertEqual(r["status"],"open")
        self.assertEqual(r["take_profit"],150)
        self.assertEqual(r["extension_count"],1)
        self.assertEqual(r["stop_trailing_effective_from"],11700)
        self.assertGreater(r["active_stop_loss"],90)
    def test_no_confirmation_exit_next_open_not_touch_price(self):
        with patch.object(t,"fresh_structure_break",return_value=None):
            r=t.advance(self.row(),self.bars(),self.clock(11700))
        self.assertEqual(r["status"],"open")
        self.assertEqual(r["exit_next_open"],"checkpoint_no_confirmed_continuation")
        b=self.bars()+[{"t":11700,"o":115,"h":116,"l":114,"c":115}]
        r=t.advance(r,b,self.clock(12000))
        self.assertEqual(r["exit_price"],115)
        self.assertEqual(r["closed_at"],11700)
        self.assertEqual(r["status"],"win")
    def test_never_skip_unaccepted_touched_zone(self):
        r=self.row()
        r["target_candidates"].insert(1,{"price":122,"acceptance":125,"kind":"opposing_IFVG"})
        r["favorable_extreme"]=124
        self.assertIsNone(t.next_target(r,123))
    def test_original_stop_applies_before_checkpoint_decision(self):
        b=self.bars();b[-1]["l"]=89
        r=t.advance(self.row(),b,self.clock(11700))
        self.assertEqual(r["status"],"loss")
        self.assertEqual(r["exit_price"],90)
    def test_short_next_target_is_symmetric(self):
        r={**self.row(),"direction":"short","favorable_extreme":78,
            "target_candidates":[{"price":80,"acceptance":79,"kind":"opposing_FVG"},
                                 {"price":60,"acceptance":60,"kind":"unswept_liquidity"}]}
        self.assertEqual(t.next_target(r,78),1)

if __name__=="__main__":unittest.main()
