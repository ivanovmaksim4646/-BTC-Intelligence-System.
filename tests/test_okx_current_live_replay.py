import unittest
from unittest.mock import patch
from src.okx_current_live_replay import END, replay, STEPS, LOOKBACK, LATENCY

class CurrentLiveReplayTests(unittest.TestCase):
    def frames(self):
        start=END-14400
        frames={tf:[dict(t=t,o=100.,h=101.,l=99.,c=100.) for t in range(start-LOOKBACK*step,END,step)]
                for tf,step in STEPS.items()}
        for b in frames["5m"]:
            if b["t"]==start+600:b.update(l=91.,c=92.)
        return start,frames

    def test_causal_prefix_and_real_admission_fill_management(self):
        start,frames=self.frames()
        def gate(snapshot,now):
            close=snapshot["timeframes"]["5m"]["bars"][-1]["t"]+300
            self.assertEqual(now.timestamp(),close+LATENCY)
            for tf,step in STEPS.items():
                bars=snapshot["timeframes"][tf]["bars"]
                self.assertEqual(len(bars),LOOKBACK)
                self.assertLessEqual(bars[-1]["t"]+step,close)
            plans=[]
            if close==start:
                plans=[dict(status="paper_candidate",direction="short",entry=100.,stop_loss=103.,
                            take_profit=92.,cost_bps=14.,entry_close_utc=close,
                            model="MTF_POI_QM_M15",entry_mode="pending_limit_at_confirmed_shift",
                            venue_candle_close_verified=True,fvg_optional=True,poi_kind="FVG",
                            shift_close_utc=close,poi_available_at=close,episode_id="test")]
            return dict(status="observed",structural_research=plans,reasons=[])
        with patch("src.okx_current_live_replay.structural",side_effect=gate):
            result=replay(frames,start,END)
        self.assertEqual(result["statistics"]["wins"],1)
        self.assertEqual(len(result["orders"]),1)
        self.assertEqual(result["orders"][0]["fill_bar"],start+300)
        self.assertEqual(result["orders"][0]["closed_at"],start+900)
        self.assertEqual(result["funnel"]["decision_slots"],48)
        self.assertFalse(result["historical_flow_included"])

    def test_reject_gap_before_simulation(self):
        start,frames=self.frames()
        del frames["5m"][100]
        with self.assertRaisesRegex(ValueError,"gapped history"):
            replay(frames,start,END)
