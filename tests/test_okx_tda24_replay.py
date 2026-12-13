import unittest
from src.okx_tda24_replay import routes

class PositiveContextTest(unittest.TestCase):
    def setUp(self):
        self.plan = {"direction": "long", "stop_loss": 89}
        self.e = {"shift_source": "frozen_qm", "deviation_models": [
            {"tf":"4h", "kind":"range", "conservative":{"eligible":True,
             "structural_stop_anchor":90, "target_boundary":110}, "aggressive":[]},
            {"tf":"1d", "kind":"inside_bar", "conservative":{"eligible":False},
             "aggressive":[]}]}
    def test_positive_not_unanimous(self):
        self.assertEqual([x["route"] for x in routes(self.e,self.plan)],["conservative"])
    def test_unmatched_shift_rejected(self):
        self.e["shift_source"]="not_matched"
        self.assertEqual(routes(self.e,self.plan),[])
    def test_stop_must_cover_extreme(self):
        self.plan["stop_loss"]=91
        self.assertEqual(routes(self.e,self.plan),[])
    def test_short_aggressive(self):
        self.plan={"direction":"short","stop_loss":121}
        self.e["deviation_models"]=[{"tf":"1h","kind":"range",
            "conservative":{"eligible":False},"aggressive":[{"eligible":True,
            "structural_stop_anchor":120,"target_boundary":100}]}]
        self.assertEqual(routes(self.e,self.plan)[0]["route"],"aggressive")
        self.plan["stop_loss"]=119
        self.assertEqual(routes(self.e,self.plan),[])
    def test_no_context_no_admission(self):
        self.e["deviation_models"]=[]
        self.assertEqual(routes(self.e,self.plan),[])

if __name__=="__main__":
    unittest.main()
