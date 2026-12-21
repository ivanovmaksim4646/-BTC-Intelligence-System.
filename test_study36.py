import unittest
from study36 import replay,admit

def plan(**kw):
    p=dict(direction='long',entry=10000,stop_loss=9900,take_profit=10300,
        paper_only=True,episode_id='long:0',entry_close_utc=0,shift_close_utc=0,
        poi_available_at=0,model='MTF_POI_QM_M15',poi_kind='IFVG',
        source36='structural',management='fta_or_ltf_shift_be_v1',fta=10100,cost_bps=14)
    return dict(p,**kw)

def bar(t,l=9999,h=10050,o=10020,c=10020):
    return dict(t=t,l=l,h=h,o=o,c=c)

def simulate(ps,*bars):
    rows=[bar(0),bar(300),*bars]
    return replay(ps,rows,0,len(rows)*300)

class Study36(unittest.TestCase):
    def test_duplicates(self):
        s,r,_=simulate([plan(),plan(model='KEY_SWEEP_SHIFT_M15',source36='context')])
        self.assertEqual((len(r),len(r[0]['evidence36']),s['counts']['duplicate']),(1,2,1))
    def test_conflict(self):
        p=plan(direction='short',stop_loss=10100,take_profit=9700,fta=9900)
        s,r,_=simulate([p,plan()])
        self.assertEqual((len(r),s['counts']['conflict']),(0,2))
    def test_risk(self):
        r=admit(plan())
        self.assertAlmostEqual(r['risk_usd'],10)
        self.assertLessEqual(r['quantity_btc']*r['entry'],5000)
        for p in (plan(take_profit=10200),plan(poi_available_at=300),plan(shift_close_utc=300),
                  plan(entry_mode='market_next_m5_open'),plan(cost_bps=0)):
            self.assertIsNone(admit(p))
    def test_no_trail(self):
        s,r,_=simulate([plan()],bar(600,h=10200),bar(900,l=9890))
        self.assertEqual(r[0]['active_stop_loss'],9900)
        self.assertEqual(s['losses'],1)
        self.assertAlmostEqual(s['total_r'],-1)
    def test_short_deviation(self):
        p=plan(direction='short',stop_loss=10100,take_profit=9700,fta=9900,source36='dev28',model='EDGE')
        s,r,_=simulate([p],bar(600,l=9600))
        self.assertEqual(s['wins'],1)
        self.assertEqual(r[0]['fill_bar'],300)
    def test_gap(self):
        s,r,_=simulate([plan()],bar(600,l=9700,h=9850,o=9800,c=9800))
        self.assertLess(s['total_r'],-1)
    def test_busy_and_ambiguous(self):
        s,r,_=simulate([plan(),plan(entry_close_utc=300)],bar(600,l=9800,h=10400))
        self.assertEqual((s['counts']['busy'],s['censored'],s['closed']),(1,1,0))
    def test_missing_bar(self):
        with self.assertRaises(ValueError):
            simulate([plan()],bar(900))
    def test_repeat(self):
        s,r,_=simulate([plan(),plan(entry_close_utc=900)],bar(600,h=10400),bar(900))
        self.assertEqual((s['wins'],s['counts']['repeat']),(1,1))

    def test_key_touch_and_sweep(self):
        from levels36 import IndependentContextPolicy
        for low,model in [(9999,'KEY_LEVEL_REACTION_M15'),(9998,'MAJOR_LIQUIDITY_SWEEP_M15')]:
            h={'1d':[bar(0)],'1h':[],'4h':[],'15m':[bar(86400,l=low)]}
            policy=IndependentContextPolicy(h)
            ctx=policy.context(dict(direction='long',head_open=86400,shift_close=89100))
            self.assertEqual(ctx['model'],model)

    def test_pending_cancellation(self):
        from unittest.mock import patch
        from study36 import fixed
        with patch('src.forward_paper_journal_v1.opposing_shift',return_value=True):
            r=fixed(admit(plan()),[bar(300,l=10010,h=10120),bar(600,l=10010,h=10140)])
            self.assertEqual(r['status'],'cancelled')
            self.assertIn('opposing_15m',r['cancel_reason'])

    def test_competing_order_independence(self):
        a,b=plan(),plan(entry=10001,source36='dev28',model='EDGE')
        self.assertEqual(simulate([a,b]),simulate([b,a]))

if __name__=='__main__':
    unittest.main()

