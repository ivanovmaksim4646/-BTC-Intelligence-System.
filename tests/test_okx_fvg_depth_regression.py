import datetime as dt
import json
from pathlib import Path
import unittest
from src.okx_entry_evidence_gate_v1 import fvg_test_depth
from src.okx_m15_structural_gate import evaluate
from src.forward_paper_journal_v1 import apply_depth_policy_correction

def replay_values(values,side="long"):
    bars=[]
    for i,low in enumerate(values):
        b={"t":3600+i*900,"o":115,"h":116,"l":low,"c":115}
        if side=="short":b={**b,"o":200-b["o"],"h":200-b["l"],"l":200-b["h"],"c":200-b["c"]}
        bars.append(b)
    zone={"kind":"FVG","direction":side,"available_at":3600,"low":100 if side=="long" else 90,"high":110 if side=="long" else 100}
    end=3600+len(bars)*900
    return fvg_test_depth({"15m":{"bars":bars}},"1h",zone,end,end-900,end)

class FVGDepthTests(unittest.TestCase):
    def test_first_and_contiguous_touch_is_one_test(self):
        for side in ("long","short"):
            r=replay_values([114,107,105],side)
            self.assertTrue(r["valid"],r)
            self.assertEqual(r["test_number"],1)
    def test_shallow_equal_and_deeper_for_both_directions(self):
        for side in ("long","short"):
            for value in (106,105):
                r=replay_values([105,114,value],side)
                self.assertEqual(r["reason"],"fvg_repeat_test_not_deeper")
            r=replay_values([105,114,104],side)
            self.assertTrue(r["valid"],r)
            self.assertEqual(r["test_number"],2)
            self.assertEqual(r["current_depth_pct"],60)
    def test_compare_deepest_of_all_previous_visits(self):
        for side in ("long","short"):
            self.assertEqual(replay_values([102,114,107,114,105],side)["reason"],"fvg_repeat_test_not_deeper")
    def test_wick_full_fill_rejects_even_when_body_recovers(self):
        for side in ("long","short"):
            self.assertEqual(replay_values([100,114,104],side)["reason"],"fvg_full_fill")
            self.assertEqual(replay_values([107,114,100],side)["reason"],"fvg_full_fill")
    def test_gap_is_not_mistaken_for_first_touch(self):
        z={"direction":"long","low":100,"high":110,"available_at":3600}
        b={"t":4500,"o":115,"h":116,"l":105,"c":115}
        self.assertEqual(fvg_test_depth({"15m":{"bars":[b]}},"1h",z,5400,4500,5400)["reason"],"fvg_depth_history_unavailable")
    def test_higher_history_is_not_double_counted_and_future_ignored(self):
        z={"direction":"long","low":100,"high":110,"available_at":3600}
        h1=[{"t":3600,"o":115,"h":116,"l":103,"c":115}]
        m15=[{"t":7200,"o":115,"h":116,"l":114,"c":115},{"t":8100,"o":115,"h":116,"l":105,"c":115},
             {"t":9000,"o":115,"h":116,"l":99,"c":115}]
        frames={"1h":{"bars":h1},"15m":{"bars":m15}}
        r=fvg_test_depth(frames,"1h",z,9000,8100,9000)
        self.assertEqual(r["reason"],"fvg_repeat_test_not_deeper")
        self.assertEqual(r["previous_deepest"],103)
        self.assertEqual(fvg_test_depth(frames,"1h",z,9000,8100,9900)["reason"],"fvg_full_fill")
    def test_dec11_actual_signal_blocked(self):
        d=json.loads((Path(__file__).parent/"fixtures"/"okx_20261211_fvg_depth_regression.json").read_text())
        close=d["shift_close"];now=dt.datetime.fromtimestamp(close+30,dt.timezone.utc)
        r=evaluate(d["snapshot"],now)
        self.assertEqual(r["status"],"observed")
        q=next(x for x in r["shifts"] if x["direction"]=="long" and x["shift_close"]==close)
        for tf in ("1h","4h"):
            z=next(x for x in q["poi_rejections"] if x["htf"]==tf and x["low"]==45379.9)
            depth=z["fvg_depth"]
            self.assertEqual(depth["reason"],"fvg_repeat_test_not_deeper",depth)
            self.assertEqual(depth["previous_deepest"],45503)
            self.assertEqual(depth["current_extreme"],45610.7)
        self.assertFalse(any(x["status"]=="paper_candidate" and x["entry"]==45700.1 for x in r["structural_research"]))
        print("DEC11_DEPTH_REGRESSION",json.dumps(q,separators=(",",":")),flush=True)
    def test_pending_correction_never_rewrites_filled_or_other_orders(self):
        now=dt.datetime(2026,12,11,18,0,tzinfo=dt.timezone.utc)
        row={"id":"4f3da521daac0fdabeb56396","source":"OKX BTC-USDT-SWAP","paper_only":True,"status":"pending"}
        corrected=apply_depth_policy_correction(row,now)
        self.assertEqual(corrected["status"],"cancelled")
        self.assertEqual(corrected["cancelled_at"],int(now.timestamp()))
        for status in ("open","win","loss","be","cancelled","censored_entry_bar"):
            x={**row,"status":status}
            self.assertEqual(apply_depth_policy_correction(x,now),x)
        x={**row,"id":"another"}
        self.assertEqual(apply_depth_policy_correction(x,now),x)

if __name__=="__main__":unittest.main()
