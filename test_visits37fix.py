import unittest
from visits37fix import observe5
class Test(unittest.TestCase):
 def run_case(self,side,prices,pois=[]):
    bars=[dict(t=300*i,l=l,h=h,c=c) for i,(l,h,c) in enumerate(prices)]
    return observe5(dict(first_opposite=-3600,confirmed_at=0,impulse_direction=side,low=100,high=200),3600,bars,len(bars)*300,pois)
 def test_alternate(self):
    a=self.run_case('short',[(150,202,180),(99,120,110),(98,130,115),(180,200,190)])
    self.assertEqual([(x['side'],x['at']) for x in a['events']],[('long',600),('short',1200)])
 def test_mirror(self):
    a=self.run_case('long',[(90,130,120),(180,202,185)])
    self.assertEqual([x['side'] for x in a['events']],['short'])
 def test_near(self):
    z=dict(direction='long',available_at=0,low=103,high=108,tf='1h',kind='OB',gap=3)
    seq=[(105,115,112),(185,201,190)]
    a=self.run_case('short',seq,[z])
    self.assertEqual([x['kind'] for x in a['events']],['near_poi','sweep'])
    self.assertFalse(self.run_case('short',seq,[dict(z,available_at=300)])['events'])
 def test_both(self):
    self.assertEqual(self.run_case('short',[(99,201,120)])['status'],'ambiguous')
