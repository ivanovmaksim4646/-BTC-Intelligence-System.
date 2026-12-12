import datetime as dt
import unittest
from unittest.mock import patch
from src.okx_independent_liquidity_context_research_v1 import IndependentContextPolicy, MAJOR_MODEL, KEY_MODEL
from src.okx_paper_signal_v1 import evaluate, VENUE

START=1764547200
HEAD=START+7*3600

def fixture(head_low=89):
    values=[(100,105,98,101),(101,106,96,102),(102,104,90,98),
            (98,107,95,103),(103,108,97,105),(105,109,99,106),(106,110,100,104)]
    history={tf:[] for tf in ("15m","1h","4h","1d")}
    history["1h"]=[dict(t=START+i*3600,o=o,h=h,l=l,c=c) for i,(o,h,l,c) in enumerate(values)]
    history["15m"]=[dict(t=HEAD,o=100,h=101,l=head_low,c=96)]
    return history,dict(direction="long",head_open=HEAD,shift_close=HEAD+1800)

class Tests(unittest.TestCase):
    def test_confirmed_h1_sweep_independent_of_any_poi(self):
        h,q=fixture()
        p=IndependentContextPolicy(h)
        with patch.object(p,"higher_zones",side_effect=AssertionError("POI must not be required")):
            ctx=p.context(q)
        self.assertEqual(ctx["model"],MAJOR_MODEL)
        self.assertEqual(ctx["evidence"][0]["level"],90)
        self.assertEqual(ctx["evidence"][0]["tf"],"1h")
    def test_touch_is_not_sweep_key_level_separate(self):
        h,q=fixture(90);h["1h"]=[]
        p=IndependentContextPolicy(h)
        with patch.object(p,"key_levels",return_value=[("PDL",90,HEAD,"l")]):
            ctx=p.context(q)
        self.assertEqual(ctx["model"],KEY_MODEL)
        self.assertEqual(ctx["evidence"][0]["type"],"key_level_reaction")
    def test_previously_swept_pivot_not_major(self):
        h,q=fixture()
        h["1h"][-1]["l"]=89
        self.assertIsNone(IndependentContextPolicy(h).context(q))
    def test_incomplete_coverage_not_unswept(self):
        h,q=fixture()
        del h["1h"][-1]
        self.assertIsNone(IndependentContextPolicy(h).context(q))
    def test_local_micro_pivot_alone_not_major(self):
        h,q=fixture()
        h["1h"]=[]
        self.assertIsNone(IndependentContextPolicy(h).context(q))
    def test_both_independent_routes_admit_without_origin(self):
        now=dt.datetime(2026,11,26,12,tzinfo=dt.timezone.utc)
        close=int(now.timestamp())-300
        shift=close//900*900
        c={"source":VENUE,"classification":"okx_confluence_research_only","generated_at_utc":now.isoformat(),
           "m5_close_s":close,"watch_direction":None,"missing":[],"conflicts":[]}
        for model,kind in ((MAJOR_MODEL,"major_liquidity_sweep"),(KEY_MODEL,"key_level_reaction")):
            p={"direction":"long","entry_close_utc":close,"status":"paper_candidate","entry":100,"stop_loss":99,
               "take_profit":104,"cost_bps":14,"model":model,"entry_mode":"pending_limit_at_confirmed_shift",
               "shift_close_utc":shift,"poi_available_at":shift,"poi_kind":"IFVG","fvg_optional":True,
               "venue_candle_close_verified":True,"context_type":kind,"context_evidence":[{"level":95}],"origin_pois":[]}
            g={"source":VENUE,"classification":"independently_reconstructed_okx_paper_hypotheses","generated_at_utc":now.isoformat(),
               "diagnostics":{"latest_m5_close_s":close},"structural_research":[p]}
            self.assertEqual(evaluate(c,g,now)["decision"],"LONG")
            p["context_evidence"]=[]
            self.assertIsNone(evaluate(c,g,now)["paper_signal"])
if __name__=="__main__":unittest.main()
