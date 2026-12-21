"""Non-market integration test. Isolate synthetic history from research data."""
from pathlib import Path
import tempfile, os, sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
temp=tempfile.TemporaryDirectory()
os.chdir(temp.name)
from src import okx_live_parity_replay_v1 as base
from src.okx_tda_v18_pnl import digest
import math,json,random,runpy,sys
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
for p in ['rec28','sources36','scan30','dev28','dev30','dev30 --weekly']:
 sys.argv=p.split()
 print(p,flush=True)
 runpy.run_module(sys.argv[0],run_name='__main__',alter_sys=True)
runpy.run_module('study36',run_name='__main__',alter_sys=True)
assert Path('sources36.jsonl').stat().st_size>0
assert Path('scan30.jsonl').stat().st_size>0
assert json.loads(Path('out36/summary.json').read_text())['orders']>0
os.chdir(root)
temp.cleanup()
