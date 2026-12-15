import unittest
from src.ai_shadow_validation import geometry,samples,VENUE
class TestGeometry(unittest.TestCase):
    r=dict(entry=100,direction='short',stop_loss=101,take_profit=98,source=VENUE,
           paper_only=True,status='win',id='x',episode_id='y',issued_at_utc=100,
           fill_bar=110,closed_at=120,pnl_usd=2,risk_usd=1,r_multiple=2)
    def test_invariance(self):
        self.assertEqual(geometry(self.r),geometry(dict(self.r,status='loss',exit_price=101,r_multiple=-1)))
        self.assertEqual(geometry(self.r)['rr'],2)
    def test_invalid(self):
        for changes in [dict(closed_at=110),dict(r_multiple=3),dict(stop_loss=99)]:
            with self.assertRaises(ValueError): list(samples([dict(self.r,**changes)]))
    def test_no_fill(self):
        self.assertEqual(list(samples([dict(self.r,status='cancelled')])),[])
    def test_duplicate(self):
        with self.assertRaises(ValueError): list(samples([self.r,self.r]))
