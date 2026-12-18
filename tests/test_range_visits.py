import unittest
from src.range_visits import observe
class Visits(unittest.TestCase):
 def check_visit(self,up,at):
    b=dict(low=90,high=110,confirmed_at=900,first_opposite=0,impulse_direction='short' if up else 'long')
    p=dict(direction='long' if up else 'short',tf='4h',kind='OB',available_at=at,gap=0,low=90 if up else 107,high=93 if up else 110)
    return observe(b,900,[dict(t=900,l=91 if up else 105,h=95 if up else 109,c=94 if up else 106)],1800,[p])
 def test_visit(self):
    for up in (True,False):
        v=self.check_visit(up,900)
        self.assertEqual(v['events'][0]['kind'],'near_poi')
        self.assertFalse(v['order_allowed'])
 def test_future(self):
    v=self.check_visit(True,1800)
    self.assertEqual(v['events'],[])
    self.assertEqual(v['status'],'observing')
