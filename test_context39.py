import unittest
from context39 import principal,accepted_outside,inside_state
from src.range_visits import observe
class TestContext(unittest.TestCase):
 def test_parent(self):
    a=dict(low=90,high=110,confirmed_at=0)
    b=dict(low=95,high=105,confirmed_at=0)
    self.assertEqual(principal([a,b],[]),(a,1))
    self.assertEqual(principal([a,dict(low=100,high=120,confirmed_at=0)],[]),(None,2))
 def test_wick_not_acceptance(self):
    b=dict(low=90,high=110,confirmed_at=0)
    bars=[dict(t=0,l=88,h=100),dict(t=1,l=91,h=105)]
    self.assertFalse(accepted_outside(b,bars))
    self.assertTrue(accepted_outside(b,[dict(t=0,l=111,h=120),dict(t=1,l=112,h=121)]))
 def test_alternation_near_poi(self):
    b=dict(low=90,high=110,confirmed_at=900,first_opposite=0,impulse_direction='short')
    seq=[dict(t=900,l=91,h=100,c=99),dict(t=1800,l=99,h=111,c=105)]
    p=[dict(direction='long',low=91,high=93,available_at=900,tf='1h',kind='FVG',gap=1,invalid=None)]
    d=observe(b,900,seq,2700,p)
    self.assertEqual([x['side'] for x in d['events']],['long','short'])
    self.assertEqual(d['events'][0]['kind'],'near_poi')
 def test_nested_ib(self):
    a=dict(t=0,o=100,c=101,l=90,h=110)
    b=dict(t=1,o=101,c=102,l=95,h=105)
    c=dict(t=2,o=102,c=101,l=99,h=103)
    self.assertEqual(inside_state([a,b,c],1,3)['mother_low'],90)
if __name__=='__main__':unittest.main()
