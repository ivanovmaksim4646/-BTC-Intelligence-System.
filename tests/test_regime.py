import unittest
from src.deviation_regime import phase,choose
B=dict(low=90,high=110,confirmed_at=0)
def seq(*x):return [dict(t=i*900,l=l,h=h,c=c) for i,(l,h,c) in enumerate(x)]
class Test(unittest.TestCase):
 def test_follow(self):
    a=seq((85,92,88),(86,91,87),(80,87,83),(82,95,93),(89,98,97))
    for i,s in enumerate(['outside','failed_reclaim','continuation','reclaimed','held'],1):
        self.assertEqual(phase(B,'long',a,0,i*900),s)
        self.assertEqual(phase(B,'long',a[:i],0,i*900),s)
        mirror=[dict(t=b['t'],l=200-b['h'],h=200-b['l'],c=200-b['c']) for b in a]
        self.assertEqual(phase(B,'short',mirror,0,i*900),s)
 def test_ambiguous(self):
    self.assertEqual(phase(B,'long',seq((88,112,92)),0,900),'opposite_or_ambiguous')
    self.assertEqual(phase(B,'long',[],0,900),'unknown')
 def test_competing(self):
    def item(l,m,n):
        return dict(bounds=dict(low=l,high=110,method=m),midpoint_history=dict(reactions=n,passages=0)),'reclaimed'
    a=item(90,'structural_correction_bos',1);b=item(91,'local',1)
    self.assertEqual(choose([a,b]),('preferred',(90,110)))
    self.assertEqual(choose([b,a,a]),choose([a,b]))
    self.assertEqual(choose([b,item(92,'local',0)])[0],'ambiguous')
