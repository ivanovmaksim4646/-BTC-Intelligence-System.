import unittest
import datetime as dt
from src.okx_paper_signal_v1 import evaluate, VENUE
NOW=dt.datetime(2026,11,26,12,0,tzinfo=dt.timezone.utc)
def fixture():
    close=int(NOW.timestamp())-300
    c={"source":VENUE,"classification":"okx_confluence_research_only","generated_at_utc":NOW.isoformat(),"m5_close_s":close,"watch_direction":"long","missing":[],"conflicts":[]}
    g={"source":VENUE,"classification":"independently_reconstructed_okx_paper_hypotheses","generated_at_utc":NOW.isoformat(),"diagnostics":{"latest_m5_close_s":close},"structural_research":[{"direction":"long","entry_close_utc":close,"status":"paper_candidate","entry":100,"stop_loss":99,"take_profit":104,"cost_bps":14}]}
    return c,g
class Tests(unittest.TestCase):
    def test_complete(self):
        r=evaluate(*fixture(),now=NOW)
        self.assertEqual(r["decision"],"LONG")
        self.assertFalse(r["execution_enabled"])
    def test_advisory_missing_does_not_veto_verified_candidate(self):
        c,g=fixture();c["missing"]=["macro","breadth","reconciled_flow_4h"]
        r=evaluate(c,g,NOW)
        self.assertEqual(r["decision"],"LONG")
        self.assertIn("advisory_missing_macro",r["warnings"])
        self.assertFalse(r["execution_enabled"])
    def test_core_missing_still_blocks_paper(self):
        c,g=fixture();c["missing"]=["macro","reconciled_flow_15m"]
        self.assertIsNone(evaluate(c,g,NOW)["paper_signal"])
    def test_low_rr(self):
        c,g=fixture();g["structural_research"][0]["take_profit"]=102
        self.assertEqual(evaluate(c,g,NOW)["decision"],"NO_TRADE")
    def test_mismatch(self):
        c,g=fixture();g["diagnostics"]["latest_m5_close_s"]-=300
        self.assertEqual(evaluate(c,g,NOW)["decision"],"NO_TRADE")

    def test_heatmap_optional_only(self):
        c,g=fixture();c["missing"]=["liquidation_heatmap"]
        r=evaluate(c,g,NOW)
        self.assertEqual(r["decision"],"LONG")
        self.assertIn("liquidation_heatmap_unavailable",r["warnings"])
        c["missing"].append("reconciled_flow_4h")
        self.assertEqual(evaluate(c,g,NOW)["decision"],"LONG")

    def test_advisory_missing_and_conflict_exposes_watch_only(self):
        c,g=fixture()
        c["missing"]=["macro","reconciled_flow_4h"]
        c["conflicts"]=["spot_futures_disagree_1h"]
        c["watch_direction"]=None
        r=evaluate(c,g,NOW)
        self.assertEqual(r["decision"],"NO_TRADE")
        self.assertIsNone(r["paper_signal"])
        self.assertEqual(len(r["context_diagnostics"]["watch_candidates"]),1)
        self.assertFalse(r["execution_enabled"])

    def test_core_missing_blocks_watch(self):
        c,g=fixture()
        c["missing"]=["fresh_entry_gate","macro"]
        self.assertEqual(evaluate(c,g,NOW)["context_diagnostics"]["watch_candidates"],[])

    def test_watch_requires_net_rr_two(self):
        c,g=fixture()
        c["missing"]=["macro"]
        g["structural_research"][0]["take_profit"]=102
        self.assertEqual(evaluate(c,g,NOW)["context_diagnostics"]["watch_candidates"],[])

    def test_gate_diagnostics_propagated_without_admission(self):
        c,g=fixture();g["structural_research"]=[]
        g["reasons"]=["no_same_bar_independently_corroborated_okx_tv_alert"]
        c["missing"]=["macro"]
        r=evaluate(c,g,NOW)
        self.assertIsNone(r["paper_signal"])
        self.assertEqual(r["context_diagnostics"]["entry_gate_reasons"],g["reasons"])


    def test_structural_pending_limit_uses_price_not_delta_direction(self):
        c,g=fixture()
        p=g["structural_research"][0]
        shift=c["m5_close_s"]//900*900
        p.update(direction="short",entry=100,stop_loss=101,take_profit=96,
                 model="SESSION_SWEEP_M15_SHIFT",entry_mode="pending_limit_at_confirmed_shift",
                 shift_close_utc=shift,poi_available_at=shift,poi_kind="OB",
                 fvg_optional=True,venue_candle_close_verified=True)
        c["watch_direction"]="long"
        c["missing"]=["reconciled_flow_1h","reconciled_flow_15m"]
        c["conflicts"]=["spot_futures_disagree_15m"]
        r=evaluate(c,g,NOW)
        self.assertEqual(r["decision"],"SHORT")
        self.assertEqual(r["paper_signal"]["poi_kind"],"OB")
        self.assertIn("structural_context_conflict_spot_futures_disagree_15m",r["warnings"])
        self.assertFalse(r["execution_enabled"])

    def test_invalid_pending_evidence_cannot_use_legacy_route(self):
        c,g=fixture()
        p=g["structural_research"][0]
        p.update(model="MTF_POI_QM_M15",entry_mode="pending_limit_at_confirmed_shift",
                 shift_close_utc=c["m5_close_s"]//900*900,poi_available_at=c["m5_close_s"],
                 poi_kind="OB",fvg_optional=True,venue_candle_close_verified=False)
        self.assertIsNone(evaluate(c,g,NOW)["paper_signal"])
        p["venue_candle_close_verified"]=True
        p["poi_available_at"]=c["m5_close_s"]+300
        self.assertIsNone(evaluate(c,g,NOW)["paper_signal"])
        p["poi_available_at"]=c["m5_close_s"]
        p["take_profit"]=101.5
        self.assertIsNone(evaluate(c,g,NOW)["paper_signal"])

    def test_weekend_session_preview_blocked_but_mtf_still_allowed(self):
        for days in (1,2,3,4):
            now=NOW+dt.timedelta(days=days)
            c,g=fixture()
            close=int(now.timestamp())-300
            c.update(generated_at_utc=now.isoformat(),m5_close_s=close)
            g.update(generated_at_utc=now.isoformat(),diagnostics={"latest_m5_close_s":close})
            p=g["structural_research"][0]
            p.update(direction="short",entry=100,stop_loss=101,take_profit=96,entry_close_utc=close,
                     model="SESSION_SWEEP_M15_SHIFT",entry_mode="pending_limit_at_confirmed_shift",
                     shift_close_utc=close//900*900,poi_available_at=close//900*900,
                     poi_kind="IFVG",fvg_optional=True,venue_candle_close_verified=True)
            result=evaluate(c,g,now)
            self.assertEqual(result["decision"],"NO_TRADE" if days in (2,3) else "SHORT")
            p["model"]="MTF_POI_QM_M15"
            self.assertEqual(evaluate(c,g,now)["decision"],"SHORT")
