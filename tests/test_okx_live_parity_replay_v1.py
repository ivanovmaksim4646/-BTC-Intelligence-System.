import datetime as dt
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as replay

def bar(t,p=100):
    return {"t":t,"o":p,"h":p+1,"l":p-1,"c":p}

class LiveParityReplayTests(unittest.TestCase):
    def test_exact_coverage_rejects_missing_and_duplicate(self):
        bars=[bar(t) for t in range(0,1200,300)]
        self.assertEqual(replay.validate_history(bars,0,1200,300),bars)
        for bad in (bars[:2]+bars[3:],bars[:2]+[bars[1]]+bars[3:]):
            with self.assertRaises(ValueError):
                replay.validate_history(bad,0,1200,300)

    def test_snapshot_is_closed_only_and_matches_production_length(self):
        close=14400*400+600
        data={tf:[bar(t) for t in range((close//step-300)*step,(close//step+2)*step,step)]
              for tf,(_,step) in replay.FRAMES.items()}
        snap=replay.snapshot_at(data,replay.indexes(data),close)
        for tf,(_,step) in replay.FRAMES.items():
            b=snap["timeframes"][tf]["bars"]
            self.assertEqual(len(b),299)
            self.assertEqual(b[-1]["t"]+step,close//step*step)
            self.assertTrue(all(x["t"]+step<=close for x in b))
        prefix={tf:[b for b in bars if b["t"]+replay.FRAMES[tf][1]<=close] for tf,bars in data.items()}
        self.assertEqual(snap,replay.snapshot_at(prefix,replay.indexes(prefix),close))

    def test_missing_orderflow_does_not_invent_or_block_valid_structural_signal(self):
        close=14400*400
        p={"direction":"short","model":"MTF_POI_QM_M15","entry_mode":"pending_limit_at_confirmed_shift",
           "status":"paper_candidate","venue_candle_close_verified":True,"fvg_optional":True,"entry_close_utc":close,
           "shift_close_utc":close,"poi_available_at":close,"poi_kind":"FVG","entry":100,"stop_loss":101,"take_profit":96,"cost_bps":14}
        with patch.object(replay,"structural_gate",return_value={"status":"observed","structural_research":[p],"shifts":[],"reasons":[]}):
            preview,_=replay.structural_preview({},close)
        self.assertEqual(preview["decision"],"SHORT")
        self.assertIn("historical_spot_futures_flow",preview["context_diagnostics"]["core_missing"])
        row=replay.admit(preview,[],replay.now_at(close),enabled=True)
        self.assertEqual(row["eligible_from"],close+300)
        self.assertEqual(row["status"],"pending")

    def test_missing_flow_does_not_admit_legacy_candidate(self):
        close=14400*400
        with patch.object(replay,"structural_gate",return_value={"status":"observed","structural_research":[],"shifts":[],"reasons":[]}):
            preview,_=replay.structural_preview({},close)
        self.assertEqual(preview["decision"],"NO_TRADE")

    def test_real_archived_regression_remains_risk_blocked(self):
        archive=json.loads((Path(__file__).parent/"fixtures"/"okx_20261201_m15_ifvg_regression.json").read_text())["snapshot"]
        close=int(dt.datetime(2026,12,1,13,30,tzinfo=dt.timezone.utc).timestamp())
        now=replay.now_at(close)
        snap={**archive,"collected_at_utc":now.isoformat(),"timeframes":{}}
        for tf,(_,step) in replay.FRAMES.items():
            snap["timeframes"][tf]={**archive["timeframes"][tf],"bars":[b for b in archive["timeframes"][tf]["bars"] if b["t"]+step<=close]}
        preview,observed=replay.structural_preview(snap,close)
        self.assertEqual(observed["status"],"observed")
        self.assertTrue(any(p.get("reason")=="entry_inside_opposing_poi" and p.get("poi_kind")=="IFVG" for p in observed["structural_research"]))
        self.assertEqual(preview["decision"],"NO_TRADE")

if __name__=="__main__":
    unittest.main()
