import unittest
from src.okx_poi_context_research_v1 import FormationPolicy,directional_break,pivot_sweep
from src.okx_m15_structural_gate import ob_zones
from src.okx_entry_evidence_gate_v1 import prior_poi_zones

STEP=3600
T0=1764547200
VALUES=[
(100,103,95,98),(98,102,94,97),(97,101,90,95),
(95,104,96,100),(100,105,98,103),(103,110,101,106),
(106,107,100,103),(103,106,98,101),(101,102,89,95),
(95,115,94,112),(112,116,113,115)]
# Normalize fixture envelopes and scale to BTC-sized dollar gaps.
def series(step=STEP,sweep=True,wick_only=False):
    out=[]
    for i,(o,h,l,c) in enumerate(VALUES):
        if i==8 and not sweep:l=92
        if i==9 and wick_only:c=109
        if i==10 and wick_only:o,h,l,c=109,110,108,109
        out.append(dict(t=T0+i*step,o=o*10,h=max(h,o,c)*10,l=min(l,o,c)*10,c=c*10))
    return out

def policy(bars,tf="1h"):
    h={k:[] for k in ("15m","1h","4h","1d")};h[tf]=bars
    return FormationPolicy(h)

def zone(bars,kind,step=STEP):
    close=bars[-1]["t"]+step
    fn=ob_zones if kind=="OB" else prior_poi_zones
    formed=bars[8 if kind=="OB" else 10]["t"]
    return next(z for z in fn(bars,step,close,"long") if z["kind"]==kind and z["formed"]==formed)

class Tests(unittest.TestCase):
    def test_sweep_then_body_break_qualifies_ob(self):
        bars=series();z=zone(bars,"OB")
        e=policy(bars).qualify(z,STEP)
        self.assertEqual(e["support"]["type"],"pivot_sweep")
        self.assertLess(e["support"]["sweep_open"],e["structure_break"]["break_open"])
    def test_geometry_without_context_is_not_qualified(self):
        bars=series(sweep=False);z=zone(bars,"OB")
        self.assertIsNone(policy(bars).qualify(z,STEP))
    def test_gap_in_same_displacement(self):
        bars=series();z=zone(bars,"FVG")
        self.assertTrue(policy(bars).qualify(z,STEP))
    def test_wick_does_not_confirm(self):
        bars=series(wick_only=True)
        self.assertIsNone(directional_break(bars,STEP,bars[9]["t"],bars[10]["t"],"long"))
    def test_future_candles_cannot_change_qualification(self):
        bars=series();z=zone(bars,"OB")
        x=policy(bars[:10]).qualify(z,STEP)
        self.assertEqual(x,policy(bars).qualify(z,STEP))
    def test_local_gap_can_inherit_valid_m15_shift(self):
        bars=series(900,sweep=False);z=zone(bars,"FVG",900)
        p={"poi_kind":"FVG","direction":"long","poi_formed":z["formed"],"poi_available_at":z["available_at"],"poi_low":z["low"],"poi_high":z["high"],"model":"MTF_POI_QM_M15"}
        q={"shift_close":bars[9]["t"]+900,"head_open":bars[8]["t"],"neckline":1100}
        self.assertEqual(policy(bars,"15m").local_evidence(p,q)["type"],"linked_confirmed_m15_shift")
        q["shift_close"]=bars[7]["t"]+900
        self.assertIsNone(policy(bars,"15m").local_evidence(p,q))
    def test_width_and_inversion_policy_unchanged(self):
        p=policy([])
        z={"kind":"IFVG","direction":"short","low":47510,"high":47510.2}
        self.assertIsNone(p.qualify(z,900))
        z["high"]=47540
        self.assertEqual(p.qualify(z,900)["type"],"confirmed_inversion_unchanged")
if __name__=="__main__":unittest.main()
