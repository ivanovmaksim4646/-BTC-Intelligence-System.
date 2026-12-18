import unittest
from src.alternating_edge import sequence

def run(impulse,path,side):
    b=dict(low=10,high=20,impulse_direction=impulse,first_opposite=0,confirmed_at=900)
    bars=[dict(t=(i+1)*900,l=l,h=h) for i,(l,h) in enumerate(path)]
    return sequence(b,900,bars,len(path)*900,side)

class TestSequence(unittest.TestCase):
    def test_down(self):
        self.assertEqual(run('short',[(11,21)],'short'),'wait_long')
        self.assertEqual(run('short',[(9,14)],'long'),'ok')
        self.assertEqual(run('short',[(10,15),(12,21)],'short'),'ok')
    def test_up(self):
        self.assertEqual(run('long',[(9,15)],'long'),'wait_short')
        self.assertEqual(run('long',[(14,21),(9,14)],'long'),'ok')
        self.assertEqual(run('long',[(14,21),(9,14),(8,13)],'long'),'wait_short')
    def test_ambiguous(self):
        self.assertEqual(run('long',[(9,21)],'long'),'ambiguous')
    def test_no_future(self):
        b=dict(low=59909,high=72276,impulse_direction='short',first_opposite=0,confirmed_at=900)
        bars=[dict(t=900,l=62400,h=74030),dict(t=1800,l=70611,h=73526),dict(t=2700,l=59000,h=65000)]
        self.assertEqual(sequence(b,900,bars,1800,'short'),'wait_long')
        self.assertEqual(sequence(b,900,bars[1:],1800,'short'),'history_gap')
