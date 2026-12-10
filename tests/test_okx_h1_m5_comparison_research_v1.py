import unittest
from unittest.mock import patch
from src import okx_h1_m5_continuation_research_v1 as m
from src import okx_h1_m5_comparison_research_v1 as c

def bar(i,o,h,l,close,step=300):
    return {"t":i*step,"o":o,"h":h,"l":l,"c":close}

class H1M5Tests(unittest.TestCase):
    def test_impulse_requires_body_and_close_break(self):
        bars=[bar(i,100,102,98,99,3600) for i in range(20)]
        self.assertTrue(m.impulse(bars+[bar(20,100,101,94,94.5,3600)],20,"short"))
        self.assertFalse(m.impulse(bars+[bar(20,100,101,94,99,3600)],20,"short"))
        self.assertFalse(m.impulse(bars+[bar(20,100,101,94,97,3600)],20,"short"))
        self.assertFalse(m.impulse(bars+[bar(20,100,101,94,94.5,3600)],20,"long"))

    def test_closed_m5_shift_not_wick_and_prefix(self):
        seq=[bar(i,p,p+.4,p-.4,p) for i,p in enumerate([104,103,102,100,102,104,106,105,103,99])]
        events=m.shift_events(seq)
        short=[e for e in events if e["direction"]=="short"]
        self.assertEqual(len(short),1)
        self.assertEqual(short[0]["shift_close"],3000)
        self.assertEqual(short[0]["head_open"],1800)
        self.assertFalse(any(e["direction"]=="short" for e in m.shift_events(seq[:-1])))
        wick=[*seq[:-1],bar(9,103,104,98,102)]
        self.assertFalse(any(e["direction"]=="short" for e in m.shift_events(wick)))

    def test_context_requires_confirmed_impulse_and_touch(self):
        h=[bar(i,100,102,98,99,3600) for i in range(20)]
        h.append(bar(20,100,101,94,94.5,3600))
        start=21*3600
        b=[{"t":start+j*300,"o":p,"h":p+.3,"l":p-.3,"c":p} for j,p in enumerate([94,95,96,98,99,98,96,93])]
        z={"direction":"short","kind":"OB","low":98,"high":101,"formed":20*3600-3600,"available_at":start}
        q={"direction":"short","pivot_open":start,"head_open":start+1200}
        with patch.object(m,"prior_poi_zones",return_value=[]),patch.object(m,"ob_zones",return_value=[z]):
            self.assertEqual(len(m.context_hits(h,b,q,start+2400)),1)
            bad={**z,"available_at":start+3600}
            with patch.object(m,"ob_zones",return_value=[bad]):
                self.assertEqual(m.context_hits(h,b,q,start+2400),[])
            invalid=b+[{"t":start+2400,"o":100,"h":103,"l":99,"c":102}]
            self.assertEqual(m.context_hits(h,invalid,q,start+2700),[])

    def test_cross_model_dedup_and_priority(self):
        old={"model":"MTF_POI_QM_M15","direction":"short","correction_head_open":1800}
        p={"model":m.MODEL,"direction":"short","qm_head":2100}
        self.assertTrue(m.duplicate_cross_model(p,[old]))
        self.assertFalse(m.duplicate_cross_model({**p,"direction":"long"},[old]))
        self.assertFalse(m.duplicate_cross_model({**p,"qm_head":2700},[old]))
        with patch.object(m,"evaluate",side_effect=AssertionError("fallback should not run")):
            preview={"paper_signal":{"model":"MTF_POI_QM_M15","direction":"short","qm_head":1800}}
            self.assertEqual(c.selected(preview,{},None,2400,[],True)[0],preview)
            self.assertEqual(c.selected(preview,{},None,2400,[],False)[0],preview)

    def test_selection_rejects_opposite_same_close(self):
        p={"direction":"short","status":"paper_candidate","shift_close_utc":3000,"entry":100,"stop_loss":101,"take_profit":96}
        self.assertIsNone(m.choose([p,{**p,"direction":"long"}]))
        self.assertEqual(m.choose([p]),p)

if __name__=="__main__":
    unittest.main()
