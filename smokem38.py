"""Non-market integration test. Isolate synthetic history from research data."""
from pathlib import Path
import tempfile, os, sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
temp=tempfile.TemporaryDirectory()
os.chdir(temp.name)
from src import okx_live_parity_replay_v1 as base
from src.okx_tda_v18_pnl import digest
import json,random,runpy,sys
base.END="2025-12-13"
start,end=map(base.utc_date,(base.START,base.END))
random.seed(36)
raw={}
x=65000.
for t in range(start-60*86400,end,300):
 o=x;x+=random.gauss(0,90)
 raw[t]=dict(t=t,o=o,c=x,h=max(o,x)+40,l=min(o,x)-40)
def bars(s):
 for t in range(base.first_required(start,s),end,s):
  v=[raw[j] for j in range(t,t+s,300)]
  yield dict(t=t,o=v[0]['o'],c=v[-1]['c'],h=max(b['h'] for b in v),l=min(b['l'] for b in v))
h={k:list(bars(s)) for k,(_,s) in base.FRAMES.items()}
json.dump(h,open('history26.json','w'))
json.dump(dict(history={k:dict(sha256=digest(b)) for k,b in h.items()}),open('control.json','w'))
for p in ['rec28','plans28 plans28.jsonl','sources36','scan30','dev28','dev30','dev30 --weekly']:
 sys.argv=p.split()
 print(p,flush=True)
 runpy.run_module(sys.argv[0],run_name='__main__',alter_sys=True)
import modules38
m,u=modules38.streams()
modules38.evaluate(h,start,end,m)
from paper_modules38 import ShadowBook
from collections import defaultdict
stream=defaultdict(lambda:defaultdict(list))
for k,plans in m.items():
    for plan in plans:
        stream[plan['entry_close_utc']][k].append(plan)
book=ShadowBook()
for b in h['5m']:
    if b['t']+300<end:
        book.close(base.VENUE,b,stream.get(b['t']+300,{}))
    else:
        book.close(base.VENUE,b,{})
def signature(rows):
    return [(r['id'],r['status'],r.get('fill_bar'),r.get('closed_at'),r.get('pnl_usd')) for r in rows]
for k,rows in book.rows.items():
    control=json.loads(Path('out38',k+'.json').read_text())['rows']
    assert signature(rows)==signature(control),(k,signature(rows),signature(control))
print('checked',len(m),'modules',sum(map(len,book.rows.values())),'orders')
os.chdir(root)
temp.cleanup()
