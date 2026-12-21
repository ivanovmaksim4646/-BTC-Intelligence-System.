import unittest
from unittest.mock import patch
from study37 import portfolio, delta
from test_study36 import plan,bar

class Paired(unittest.TestCase):
    def replay(self,ps,bars,cancel=True):
        return portfolio(ps,bars,[x['t'] for x in bars],{},cancel)

    def test_pre_fill_only(self):
        p=plan(group37='core_struct')
        bars=[bar(0),bar(300,l=10010,h=10120),bar(600,l=10010,h=10140),
              bar(900),bar(1200,h=10200),bar(1500,l=9880)]
        with patch('src.forward_paper_journal_v1.opposing_shift',return_value=True):
            self.assertEqual(self.replay([p],bars)[0]['cancelled'],1)
            r=self.replay([p],bars,False)[1][0]
            self.assertEqual((r['status'],r['active_stop_loss']),('loss',9900))

    def test_occupancy(self):
        p=plan(group37='core_struct',entry_close_utc=300,episode_id='second')
        q=plan(group37='dev30',extreme_open=-900)
        bars=[bar(0),bar(300),bar(600),bar(900,h=10400)]
        a=self.replay([p],bars)[1]
        s,b,blocked=self.replay([p,q],bars)
        self.assertEqual(blocked[0][-1],'occupied')
        d=delta(a,b)
        self.assertEqual((d['added']['n'],d['displaced']['n']),(1,1))

    def test_priority(self):
        p=plan(group37='core_struct')
        q=plan(group37='dev30',range_bounds=[9800,10300])
        s,r,b=self.replay([q,p],[bar(0),bar(300),bar(600,h=10400)])
        self.assertEqual((r[0]['group37'],s['wins'],b[0][-1]),('core_struct',1,'priority'))

    def test_future(self):
        with self.assertRaises(AssertionError):
            self.replay([plan(group37='dev30',poi_available_at=300)],[bar(0)])

    def test_empty(self):
        self.assertEqual(self.replay([], [bar(0)])[0]['orders'],0)

if __name__=='__main__': unittest.main()
