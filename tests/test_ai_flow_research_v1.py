import unittest
from src.ai_flow_research_v1 import features,ideas,replay
class AIFlow(unittest.TestCase):
    def fixture(self):
        bars={t:dict(t=t,o=100,h=101,l=99,c=100) for t in range(300,4800,300)}
        idx={(i,t+300):dict(volume_btc_reconciled=10,delta_btc_reconciled=0) for i in ("BTC-USDT","BTC-USDT-SWAP") for t in bars}
        return idx,bars
    def test_missing(self):
        i,b=self.fixture();self.assertIsNotNone(features(i,b,4800));i.pop(next(iter(i)));self.assertIsNone(features(i,b,4800))
    def test_neutral(self):
        i,b=self.fixture();self.assertEqual(ideas(i,b,4800),[])
    def test_momentum(self):
        i,b=self.fixture()
        for k in i:
            if k[1]>=4200:i[k]=dict(volume_btc_reconciled=30,delta_btc_reconciled=15)
        b[4500]=dict(t=4500,o=100,h=104,l=99,c=103)
        x=ideas(i,b,4800);self.assertEqual([p["model"] for p in x],["AI_MOMENTUM"])
        r=replay(i,b)["AI_MOMENTUM"];self.assertEqual(r[0]["status"],"pending")
