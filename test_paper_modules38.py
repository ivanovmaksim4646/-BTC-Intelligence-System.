import json
import sys
import unittest
import zipfile
from paper_modules38 import ShadowBook, REGISTRY, base, proposal
from test_study36 import bar,plan

CORE='core37'
SWEEP='solo_MAJOR_SWEEP_QM_M15'
RANGE='solo_ranges32'
def sample(k,**kw):
    d=dict(entry_close_utc=900,shift_close_utc=900,poi_available_at=900)
    if k==CORE:
        d.update(group37='core_struct')
    elif k==RANGE:
        d.update(group37='dev30',model='EDGE_CONSERVATIVE_RECLAIM_WAIT_RETEST',
                 range_bounds=[9900,10300],extreme_open=0)
    else:
        d.update(group37=k[5:],model=k[5:])
    return plan(**dict(d,**kw))


class BookTests(unittest.TestCase):
    def setUp(self):
        self.book=ShadowBook()
    def apply(self,b,ps=None):
        return self.book.close(base.VENUE,b,ps or {})
    def test_exact(self):
        result=self.apply(bar(600),{k:[sample(k)] for k in (CORE,SWEEP)})
        self.assertEqual(len(result['plans']),1)
        self.assertEqual(set(result['plans'][0]['modules']),{CORE,SWEEP})
        self.assertFalse(result['telegram_enabled'] or result['execution_enabled'])
        self.assertEqual(self.book.rows[SWEEP][0]['status'],'pending')
    def test_separate_targets(self):
        result=self.apply(bar(600),{CORE:[sample(CORE)],RANGE:[sample(RANGE,take_profit=10500)]})
        self.assertEqual(result['classification'],'alternatives')
        self.apply(bar(900,h=10600))
        self.assertEqual(self.book.rows[CORE][0]['status'],'pending')
        self.apply(bar(1200))
        self.apply(bar(1500,h=10350))
        self.apply(bar(1800,l=9880))
        self.assertEqual(self.book.rows[CORE][0]['status'],'win')
        self.assertEqual(self.book.rows[RANGE][0]['status'],'loss')
    def test_opposing(self):
        other=sample(SWEEP,direction='short',stop_loss=10100,take_profit=9700,fta=9900)
        self.assertEqual(self.apply(bar(600),{CORE:[sample(CORE)],SWEEP:[other]})['classification'],'opposing')
    def test_source_time(self):
        for p in (sample(CORE,group37='dev30'),sample(CORE,pnl_usd=1),
                  sample(CORE,poi_available_at=1200),sample(CORE,entry_close_utc=600)):
            self.assertIsNone(proposal(CORE,p,900))
    def test_contiguous(self):
        self.apply(bar(600))
        with self.assertRaises(ValueError): self.apply(bar(600))
        with self.assertRaises(ValueError): self.apply(bar(1200))
        with self.assertRaises(ValueError): self.book.close('other',bar(900),{})
    def test_quarantine(self):
        with self.assertRaises(ValueError): self.apply(bar(600),{'untested':[sample(CORE)]})
        self.assertIsNone(self.book.clock)
    def test_busy_is_local(self):
        self.apply(bar(600),{CORE:[sample(CORE)]})
        self.apply(bar(900),{k:[sample(k,entry_close_utc=1200)] for k in (CORE,SWEEP)})
        self.assertEqual(len(self.book.rows[CORE]),1)
        self.assertEqual(len(self.book.rows[SWEEP]),1)
        self.assertIn((1200,CORE,'busy'),self.book.rejections)


def check_journals(file,prefix=''):
    total=0
    with zipfile.ZipFile(file) as z:
        for k in REGISTRY:
            for r in json.loads(z.read(prefix+k+'.json'))['rows']:
                p=r['plan']
                a=proposal(k,p,p['entry_close_utc'])
                if not a or any(a[f]!=r[f] for f in ('id','direction','entry','stop_loss','take_profit','eligible_from')):
                    raise ValueError((k,r['id']))
                total+=1
    print('admitted plan identities checked:',total)

if __name__=='__main__':
    if len(sys.argv)>1: check_journals(*sys.argv[1:])
    else: unittest.main()
