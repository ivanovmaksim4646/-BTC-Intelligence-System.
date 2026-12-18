"""Reference labels are tests only. Extreme is a proxy, not a labeled stop."""
import unittest
from src.edge_research import geometry,range_check,select
from src.okx_deviation_case_replay import CASES

class EdgeTests(unittest.TestCase):
    def test_examples(self):
        for case in CASES[:2]:
            r=case['reference']
            s,lo,hi,entry,extreme=[r[k] for k in ('direction','low','high','entry','extreme')]
            target=hi if s=='long' else lo
            self.assertTrue(geometry(s,lo,hi,entry,extreme,target,False)['typical_rr'])
            self.assertIsNone(geometry(s,lo,hi,entry,extreme,(lo+hi)/2,False))
            self.assertIsNone(geometry(s,lo,hi,entry,extreme,target,True))
    def test_outside(self):
        for s,e,stop,tp in [('long',89,88,110),('short',111,112,90)]:
            self.assertFalse(geometry(s,90,110,e,stop,tp,True)['typical_rr'])
            self.assertIsNone(geometry(s,90,110,e,stop,tp,False))
    def test_wrong_half(self):
        self.assertIsNone(geometry('long',90,110,101,89,110,False))
        self.assertIsNone(geometry('short',90,110,99,111,90,False))
    def test_balance(self):
        b=dict(low=90,high=110,mid=100,confirmed_at=2,first_opposite=0)
        rows=[dict(t=i,c=p,l=p-2,h=p+2) for i,p in enumerate([95,96,109,115,116,95])]
        self.assertEqual(range_check(b,rows,1,2),'two_sided_balance_unproven')
        self.assertEqual(range_check(b,rows,1,3),'ok')
        self.assertEqual(range_check(b,rows,1,4),'ok')
        self.assertEqual(range_check(b,rows,1,6),'accepted_outside')
        self.assertEqual(range_check(b,rows[1:],1,3),'missing_history')
    def test_ambiguous(self):
        def item(low):
            return dict(bounds=dict(low=low,high=110,method='first_local_pivot'),
                        midpoint_history=dict(reactions=1,passages=0)),'outside'
        self.assertEqual(select([item(90),item(92)]),('ambiguous',None))
    def test_order(self):
        from src.edge_research import fixed_exit
        row=dict(direction='long',fill_bar=0,stop_loss=90,take_profit=110)
        a=dict(t=0,l=95,h=105)
        b=dict(t=300,l=99,h=111)
        self.assertEqual(fixed_exit(row,[a,b]),'target')
        self.assertEqual(fixed_exit(row,[a,dict(b,l=89)]),'ambiguous')
        self.assertEqual(fixed_exit(row,[dict(a,h=111)]),'ambiguous')
        self.assertEqual(fixed_exit(row,[dict(a,l=89),b]),'stop')
