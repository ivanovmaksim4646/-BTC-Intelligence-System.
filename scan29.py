from src import okx_m15_structural_gate as gate,okx_fvg_width_research_v1 as width,okx_live_parity_replay_v1 as base
from multiprocessing import get_context
from pathlib import Path
import json
h=json.load(open('history26.json'));idx=base.indexes(h)
start,end=map(base.utc_date,(base.START,base.END))
gate.prior_poi_zones=width.prior_poi_zones
def scan(t):
 m=base.snapshot_at(h,idx,t)['timeframes']['15m']['bars']
 now=base.now_at(t)
 if not any(t-q['shift_close']<1800 for q in gate.qm_shifts(m)) and not any(q['shift_close'] for q in gate.session_sweep_events(m,now)):return []
 out=[]
 for at in (t,t+300,t+600):
  if not start<at<=end:continue
  snap=base.snapshot_at(h,idx,at)
  a,_=base.structural_preview(snap,at)
  if a.get('paper_signal'):out.append(a['paper_signal'])
 return out
if __name__=='__main__':
 with get_context('fork').Pool(5) as pool,open('scan29.jsonl','w') as f:
  for i,ps in enumerate(pool.imap(scan,range(start,end+1,900),chunksize=48)):
   if i%4000==0:print(i,flush=True)
   for p in ps:print(json.dumps(p),file=f)
