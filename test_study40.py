import unittest
from study40 import role_stream,extra_rejection
from test_study36 import plan

def extra(**kw):
    p=plan(source36='context',model='1h_OB_SHIFT_M15',qm_head=-900,
        ib_veto=[],tags=['POI_plus_fresh_key_sweep'],entry_mode='pending_limit_at_confirmed_shift',
        origin_poi=dict(tf='1h',kind='OB',state='active',direction='long',available_at=-3600))
    return dict(p,**kw)
class TestRoles(unittest.TestCase):
    def test_requires_context(self):
        self.assertIsNone(extra_rejection(extra()))
        self.assertEqual(extra_rejection(extra(ib_veto=['1d_opposite'])), 'inside_bar_conflict_or_unassessed')
        self.assertEqual(extra_rejection(extra(ib_veto=None)), 'inside_bar_conflict_or_unassessed')
        self.assertEqual(extra_rejection(extra(tags=['Breaker'])), 'no_separate_context_role')
    def test_future(self):
        self.assertEqual(extra_rejection(extra(poi_available_at=300)), 'future_evidence')
    def test_core_preserved(self):
        a=plan(qm_head=-900);b=extra(ib_veto=['opposed'])
        joint,_,extras=role_stream([a],[b],[])
        self.assertFalse(extras);self.assertEqual(joint[0]['entry'],a['entry']);self.assertEqual(len(joint),1)
    def test_same_head_no_new_order(self):
        a=plan(qm_head=-900); joint,counts,extras=role_stream([a],[extra()],[])
        self.assertFalse(extras);self.assertEqual(counts['already_core_episode'],1)
    def test_no_future_later_context(self):
        a=plan(qm_head=-900);joint,_,_=role_stream([a],[extra(entry_close_utc=300)],[])
        self.assertEqual(joint[0]['context40'],[])
    def test_range_proxy_not_autonomous(self):
        joint,_,extras=role_stream([],[],[plan(source36='dev28')]);self.assertEqual(joint,[])
if __name__=='__main__':unittest.main()
