import unittest
from unittest.mock import patch
from study41 import Context,daily,entry_gate,pending_gate
from study36 import replay
from test_study36 import plan,bar

def frame(direction,t=0):
    return {tf:dict(direction=direction,close=t,state='trend') for tf in ('1d','4h','1h')}
class Fake:
    def __init__(self,a,b):self.a=a;self.b=b
    def snapshot(self,t):return self.a if t==0 else self.b
class Test41(unittest.TestCase):
    def test_partial_daily_not_used(self):
        bars=[bar(t) for t in range(0,7*14400,14400)]
        self.assertEqual(len(daily(bars)),1)
        self.assertEqual(daily(bars)[0]['t'],0)
    def test_future_daily_excluded(self):
        h={'4h':[bar(t) for t in range(0,22*86400,14400)],'1h':[bar(t) for t in range(0,22*86400,3600)]}
        seen=[]
        def fake(bs,step):
            seen.append((bs[-1]['t'],step))
            return dict(report_bias=dict(confirmed_trend='long'),protected_context=dict(state='trend'))
        with patch('study41.report_structure',side_effect=fake):
            c=Context(h);q=c.snapshot(21*86400-1)
        self.assertTrue(all(t+step<=21*86400-1 for t,step in seen))
        self.assertEqual(q['1d']['close'],20*86400)
    def test_no_veto_for_mixed_or_unknown(self):
        a=frame('short');a['1d']['direction']=None
        self.assertIsNone(entry_gate(Fake(a,a),plan(),0))
        b=frame('short')
        self.assertIsNotNone(entry_gate(Fake(b,b),plan(),0))
    def test_pending_requires_new_h4_transition(self):
        row=dict(status='pending',direction='long',evidence36=[plan()])
        a=frame('long');b=frame('short',14400)
        self.assertIsNotNone(pending_gate(Fake(a,b),row,14400))
        self.assertIsNone(pending_gate(Fake(frame('short'),b),row,14400))
        self.assertIsNone(pending_gate(Fake(a,frame('short')),row,14400))
        self.assertIsNone(pending_gate(Fake(a,b),dict(row,status='open'),14400))
    def test_cancellation_precedes_future_fill(self):
        bars=[bar(0),bar(300),bar(600)]
        stats,rows,_=replay([plan()],bars,0,900,pending_review=lambda r,t: {'asof':t} if t==300 else None)
        self.assertEqual(rows[0]['status'],'cancelled')
        self.assertNotIn('fill_bar',rows[0])
        self.assertEqual(stats['counts']['htf_pending_cancel'],1)
    def test_no_change_to_open_order(self):
        bars=[bar(0),bar(300),bar(600,h=10400)]
        stats,rows,_=replay([plan()],bars,0,900,pending_review=lambda r,t:{'asof':t} if t==600 else None)
        self.assertEqual(rows[0]['status'],'win')
    def test_entry_gate(self):
        stats,rows,_=replay([plan()], [bar(0),bar(300)],0,600,admission_gate=lambda p,t: {'asof':t})
        self.assertEqual(rows,[])
        self.assertEqual(stats['counts']['htf_admission_veto'],1)
if __name__=='__main__':unittest.main()
