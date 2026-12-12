import datetime as dt
import json
import unittest
from pathlib import Path
from src.okx_m15_structural_gate import qm_shifts, ob_zones, evaluate, pending_limit_plans, prior_poi_zones

def bars(values,step=900):
    return [{"t":(1000+i)*step,"o":x,"h":x+.5,"l":x-.5,"c":x} for i,x in enumerate(values)]

class M15GateTests(unittest.TestCase):
    def test_short_shift_prefix_invariant(self):
        seq=bars([100,105,110,105,100,95,100,110,115,110,105,100,94,93])
        early=qm_shifts(seq[:12])
        self.assertFalse(any(q["direction"]=="short" for q in early))
        full=qm_shifts(seq)
        short=[q for q in full if q["direction"]=="short"]
        self.assertEqual(len(short),1)
        self.assertEqual(short[0]["shift_close"],seq[12]["t"]+900)
        self.assertEqual(short[0]["neckline"],94.5)
        self.assertEqual(qm_shifts(seq[:13]),full)
    def test_wick_does_not_confirm_shift(self):
        seq=bars([100,105,110,105,100,95,100,110,115,110,105,100,96])
        seq[-1]["l"]=90
        self.assertFalse(any(q["direction"]=="short" for q in qm_shifts(seq)))
    def test_ob_available_only_after_break_close(self):
        seq=bars([100,101,102,103,95],14400)
        seq[-2]["o"]=101
        before=seq[-1]["t"]
        self.assertEqual(ob_zones(seq,14400,before,"short"),[])
        self.assertEqual(len(ob_zones(seq,14400,before+14400,"short")),1)
    def test_wrong_venue(self):
        self.assertEqual(evaluate({"source":"Binance"})["status"],"unavailable")
    def test_real_missed_short_replay_prefixes(self):
        f=Path(__file__).parent/"fixtures"/"okx_20261127_m15_regression.json"
        archive=json.loads(f.read_text())["snapshot"]
        start=int(dt.datetime(2026,11,27,13,0,tzinfo=dt.timezone.utc).timestamp())
        end=int(dt.datetime(2026,11,27,14,45,tzinfo=dt.timezone.utc).timestamp())
        results=[]
        for close in range(start,end+1,300):
            now=dt.datetime.fromtimestamp(close+30,dt.timezone.utc)
            snap={**archive,"collected_at_utc":now.isoformat(),"timeframes":{}}
            for tf,step in (("5m",300),("15m",900),("1h",3600),("4h",14400)):
                source=archive["timeframes"][tf]
                snap["timeframes"][tf]={"status":"ok","bars":[b for b in source["bars"] if b["t"]+step<=close]}
            r=evaluate(snap,now)
            self.assertEqual(r["status"],"observed")
            for q in r["shifts"]:
                self.assertLessEqual(q["shift_close"],close)
            for p in r["structural_research"]:
                self.assertEqual(p["entry_close_utc"],close)
                self.assertLessEqual(p["shift_close_utc"],close)
                self.assertLessEqual(p["poi_available_at"],close)
            if r["shifts"] or r["structural_research"]:
                results.append({"close":close,"shifts":r["shifts"],"candidates":r["structural_research"]})
        print("M15_REAL_REPLAY",json.dumps(results,separators=(",",":")),flush=True)


    def test_pending_ob_without_fvg_or_retest(self):
        head=180000;shift=head+1800
        m15=[{"t":head+(i-3)*900,"o":o,"h":h,"l":l,"c":c}
             for i,(o,h,l,c) in enumerate([(104,107,102,105),(105,108,103,104),
                  (104,106,102,103),(103,110,103,108),(108,109,97,99)])]
        def higher(step):
            return [{"t":(5+i)*step,"o":100,"h":112,"l":l,"c":100}
                    for i,l in enumerate([90,85,80,85,90])]
        frames={"15m":{"bars":m15},"5m":{"bars":[{"t":shift-300,"o":100,"h":101,"l":98,"c":99}]},
                "1h":{"bars":higher(3600)},"4h":{"bars":higher(14400)}}
        q={"direction":"short","head_open":head,"head":110,"shift_close":shift,"neckline":102}
        self.assertEqual(prior_poi_zones(m15,900,shift,"short"),[])
        plans=pending_limit_plans(frames,q,shift,"SESSION_SWEEP_M15_SHIFT")
        self.assertEqual(len(plans),1)
        p=plans[0]
        self.assertEqual(p["status"],"paper_candidate")
        self.assertEqual(p["poi_kind"],"OB")
        self.assertEqual(p["entry"],103)
        self.assertEqual(p["take_profit"],80)
        self.assertEqual(p["shift_close_utc"],shift)
        self.assertEqual(p["entry_close_utc"],shift)
        self.assertGreaterEqual(p["rr_net_estimate"],2)
        # A historical retest cannot be converted into a new pending fill.
        frames["5m"]["bars"].append({"t":shift,"o":99,"h":103,"l":98,"c":99})
        self.assertEqual(pending_limit_plans(frames,q,shift+300,"SESSION_SWEEP_M15_SHIFT"),[])


    def test_dec1_pre_head_gap_inverts_before_short_shift(self):
        f=Path(__file__).parent/"fixtures"/"okx_20261201_m15_ifvg_regression.json"
        archive=json.loads(f.read_text())["snapshot"]
        shift=1796131800  # 14:30 Warsaw, 13:30 UTC
        def replay(close):
            now=dt.datetime.fromtimestamp(close+30,dt.timezone.utc)
            snap={**archive,"collected_at_utc":now.isoformat(),"timeframes":{}}
            for tf,step in (("5m",300),("15m",900),("1h",3600),("4h",14400)):
                snap["timeframes"][tf]={"status":"ok","bars":[b for b in archive["timeframes"][tf]["bars"] if b["t"]+step<=close]}
            return evaluate(snap,now)
        before=replay(shift-300)
        self.assertFalse(any(p["shift_close_utc"]==shift for p in before["structural_research"]))
        result=replay(shift)
        self.assertEqual(result["status"],"observed")
        q=next(q for q in result["shifts"] if q["direction"]=="short" and q["shift_close"]==shift)
        self.assertEqual(q["neckline"],60888)
        candidates=[p for p in result["structural_research"] if p["htf"]=="15m"
                    and p["poi_kind"]=="IFVG" and p["poi_formed"]==1796121900]
        self.assertEqual(len(candidates),1)
        p=candidates[0]
        self.assertLess(p["poi_formed"],q["head_open"])
        self.assertEqual(p["poi_available_at"],shift-900)
        self.assertEqual(p["entry_close_utc"],shift)
        # Risk planner remains authoritative; recognition is not admission.
        if p["status"]=="paper_candidate":
            self.assertGreaterEqual(p["rr_net_estimate"],2)
            self.assertAlmostEqual(p["entry"],61125.1)
        from src.telegram_delivery_v1 import blocked_structural_candidate
        now=dt.datetime.fromtimestamp(shift+30,dt.timezone.utc)
        gate={"source":"OKX BTC-USDT-SWAP","classification":"independently_reconstructed_okx_paper_hypotheses",
              "generated_at_utc":now.isoformat(),"diagnostics":{"latest_m5_close_s":shift},
              "m15_structural_gate":result,"structural_research":result["structural_research"]}
        alert=blocked_structural_candidate(gate,now)
        self.assertIsNotNone(alert)
        self.assertIn("M15 IFVG 61,125.1–61,194.5",alert["text"])
        self.assertIn("PAPER відхилено",alert["text"])
        self.assertIsNone(blocked_structural_candidate(gate,now,[{"episode_id":alert["episode_id"]}]))
        self.assertIsNone(blocked_structural_candidate(gate,now+dt.timedelta(minutes=8)))
        self.assertIsNone(blocked_structural_candidate({**gate,"source":"Binance"},now))
        self.assertIsNone(blocked_structural_candidate({**gate,"structural_research":[]},now))
        self.assertIsNone(blocked_structural_candidate({**gate,"structural_research":[{**p,"status":"paper_candidate"}]},now))
        print("DEC1_IFVG_REPLAY",json.dumps(result,separators=(",",":")),flush=True)
        for close in range(shift+300,shift+1801,300):
            later=replay(close)
            print("DEC1_IFVG_PREFIX",close,json.dumps(later,separators=(",",":")),flush=True)
            for candidate in later["structural_research"]:
                self.assertEqual(candidate["entry_close_utc"],close)
                self.assertLessEqual(candidate["poi_available_at"],close)
        expired=replay(shift+1800)
        self.assertTrue(any("pending_admission_window_elapsed" in q["reasons"] for q in expired["shifts"] if q["shift_close"]==shift))

    def test_pre_shift_ifvg_retest_cannot_be_reissued(self):
        from unittest.mock import patch
        head=180000;shift=head+1800
        z={"direction":"short","kind":"IFVG","low":103,"high":104,
           "formed":head-1800,"available_at":shift-900}
        frames={"15m":{"bars":[{"t":shift-900,"o":102,"h":104,"l":98,"c":99}]},
                "5m":{"bars":[{"t":shift-900,"o":102,"h":103,"l":99,"c":100},
                              {"t":shift-300,"o":100,"h":101,"l":98,"c":99}]}}
        q={"direction":"short","head_open":head,"head":110,"shift_close":shift,"neckline":102}
        with patch("src.okx_m15_structural_gate.prior_poi_zones",return_value=[z]), patch("src.okx_m15_structural_gate.ob_zones",return_value=[]):
            self.assertEqual(pending_limit_plans(frames,q,shift,"MTF_POI_QM_M15"),[])

    def test_weekend_session_is_not_calculated(self):
        from unittest.mock import patch
        from src.okx_m15_structural_gate import session_sweep_events, session_monitoring_enabled
        d=json.loads((Path(__file__).parent/"fixtures"/"okx_20261212_weekend_session_regression.json").read_text())
        close=d["shift_close"];now=dt.datetime.fromtimestamp(close+30,dt.timezone.utc)
        seq=d["snapshot"]["timeframes"]["15m"]["bars"]
        self.assertFalse(session_monitoring_enabled(now))
        self.assertEqual(session_sweep_events(seq,now),[])
        self.assertEqual(session_sweep_events(seq,now+dt.timedelta(days=1)),[])
        with patch("src.okx_m15_structural_gate.session_sweep_events",side_effect=AssertionError("session calculation on weekend")):
            result=evaluate(d["snapshot"],now)
        self.assertEqual(result["status"],"observed")
        self.assertEqual(result["session_monitoring"],"disabled_weekend")
        self.assertFalse(any(p["model"]=="SESSION_SWEEP_M15_SHIFT" for p in result["structural_research"]))
        # Time-shifted synthetic weekday control, not a real Monday signal.
        weekday=now+dt.timedelta(days=2)
        events=session_sweep_events([{**b,"t":b["t"]+172800} for b in seq],weekday)
        self.assertTrue(any(x["direction"]=="short" and x["shift_close"]==close+172800 for x in events))
    def test_warsaw_weekend_boundaries_in_winter_and_summer(self):
        from src.okx_m15_structural_gate import session_monitoring_enabled
        for friday,sunday,utc_hour in ((dt.date(2026,12,11),dt.date(2026,12,13),23),(dt.date(2026,7,10),dt.date(2026,7,12),22)):
            start=dt.datetime.combine(friday,dt.time(utc_hour),tzinfo=dt.timezone.utc)
            end=dt.datetime.combine(sunday,dt.time(utc_hour),tzinfo=dt.timezone.utc)
            self.assertTrue(session_monitoring_enabled(start-dt.timedelta(seconds=1)))
            self.assertFalse(session_monitoring_enabled(start))
            self.assertFalse(session_monitoring_enabled(end-dt.timedelta(seconds=1)))
            self.assertTrue(session_monitoring_enabled(end))

if __name__=="__main__":unittest.main()
