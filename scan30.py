from src import okx_m15_structural_gate as gate,okx_fvg_width_research_v1 as width,okx_live_parity_replay_v1 as base
from multiprocessing import get_context
from pathlib import Path
import json
h=json.load(open('history26.json'));idx=base.indexes(h)
start,end=map(base.utc_date,(base.START,base.END))
gate.prior_poi_zones=width.prior_poi_zones
from unittest.mock import patch
def alternatives(signal, raw):
 if not signal: return {}
 # Preserve conflicts and freshness decisions of the full gate.
 allowed=[p for p in raw if p.get("shift_close_utc")==signal["shift_close_utc"]
          and p.get("direction")==signal["direction"]
          and (p.get("poi_kind")=="IFVG" or p.get("model")=="SESSION_SWEEP_M15_SHIFT")]
 return allowed
original=base.signal_gate
def scan(t):
 m=base.snapshot_at(h,idx,t)['timeframes']['15m']['bars']
 now=base.now_at(t)
 if not any(t-q['shift_close']<1800 for q in gate.qm_shifts(m)) and not any(q['shift_close'] for q in gate.session_sweep_events(m,now)):return []
 out=[]
 for at in (t,t+300,t+600):
  if not start<at<=end:continue
  snap=base.snapshot_at(h,idx,at)
  last=snap["timeframes"]["5m"]["bars"][-1]["c"]
  def collect(c,g,now):
   answer=original(c,g,now)
   p=answer.get("paper_signal")
   if p:
    choices=alternatives(p,g["structural_research"])
    valid=[]
    for z in choices:
     opt=original(c,dict(g,structural_research=[z]),now).get("paper_signal")
     if opt:valid.append(opt)
    preferred=original(c,dict(g,structural_research=choices),now).get("paper_signal")
    near=min(valid,key=lambda z:abs(z["entry"]-last),default=None)
    out.append(dict(base=p,eligible=preferred,near=near,last=last,options=valid))
   return answer
  with patch.object(base,"signal_gate",collect):
   base.structural_preview(snap,at)
 return out
if __name__=='__main__':
 with get_context('fork').Pool(5) as pool,open('scan30.jsonl','w') as f:
  for i,ps in enumerate(pool.imap(scan,range(start,end+1,900),chunksize=48)):
   if i%4000==0:print(i,flush=True)
   for p in ps:print(json.dumps(p),file=f)
