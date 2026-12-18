from src import okx_tda25_replay as v,okx_tda24_replay as v24
from src.okx_tda23_inside_context import Context
from src.okx_tda22_reaction import reaction_status
from research.runner.protected_structure import ProtectedStructure
from research.runner.fibonacci_context import FibLeg
from research.baseline.replay import Frame,Bar
from collections import Counter,defaultdict
import json,bisect,sys,copy
from pathlib import Path
base=v.base
h=json.load(open('history26.json'));idx=base.indexes(h)
ib=Context(h['4h'],h['15m']);tda=v24.TDA(h)
start,end=map(base.utc_date,(base.START,base.END))
state={}
for tf,s in [('1h',3600),('4h',14400),('1d',86400)]:
 f=Frame(s);struct=ProtectedStructure();leg=FibLeg()
 for x in tda.bars[tf]:
  bar=Bar(**x,v=0,buy=0);at=bar.t+s
  f.close(bar,at);leg.close(bar,at,struct.close(bar,at,f.last))
  snap=copy.copy(leg);snap.leg=copy.copy(leg.leg)
  state[tf,at]=([z for z in f.zones if z.kind in ('Breaker','Rejection')],snap,s)
def evidence(q):
 d=1 if q['direction']=='long' else -1
 for tf,s in [('1h',3600),('4h',14400),('1d',86400)]:
  a=state.get((tf,q['touch_at']//s*s))
  if not a:continue
  for zone in a[0]:
   if zone.side!=d or not zone.lo<=q['extreme']<=zone.hi:continue
   if any((x['c']<zone.lo if d==1 else x['c']>zone.hi) for x in tda.snapshot(tf,q['shift_close']) if x['t']>=zone.born):continue
   yield dict(kind=zone.kind,tf=tf,low=zone.lo,high=zone.hi,available_at=zone.born,formed=zone.born-s,direction=q['direction'],state='active')
def calc(args):
 t,qs=args;res=[];reject=Counter()
 for at in (t,t+900):
  if at>end:continue
  frames=base.snapshot_at(h,idx,at)['timeframes']
  for p in v.old.tda.plans(frames,qs,at,'retest',reject):
   q=p['shift_evidence'];z=p['origin_poi']
   tags=v.routes(p)
   inside,ev=ib.evaluate(q,at,p['entry'])
   p['ib_veto']=inside
   if not inside and any(x['state']=='reclaimed' for x in ev.values()):tags.append('InsideBar')
   if z['kind'] in ('Breaker','Rejection'):tags.append(z['kind'])
   if z['tf']=='KEY':tags.append(z['kind'])
   if q['session']:tags.append('session')
   d=1 if p['direction']=='long' else -1
   for tf,s in [('1h',3600),('4h',14400),('1d',86400)]:
    frame=state.get((tf,at//s*s))
    if not frame:continue
    a=frame[1].snapshot(d,p['entry'],q['extreme'],q['touch_at'],at)
    if a.get('entry_pd') and a.get('head_ote'):tags.append('Fib_'+tf)
   context=tda.evaluate(p,at)
   for r in v24.routes(context,p):tags.append('context24_'+r['tf']+'_'+r['route'])
   p['tags']=tags
   p['model']='TDA28'
   p.pop('shift_evidence');p.pop('m15_fta_at_entry_plan')
   res.append(p)
 return res
def groups():
 out=defaultdict(list)
 with open(v.old.rec.ROOT/'events.jsonl') as file:
  for line in file:
   if not line.endswith('\n'):continue
   q=json.loads(line);t=q['shift_close']
   if q['pivot_proxy']=='legacy_session':continue
   origins=[r['working_poi'] for r in v.old.tda.convert(q) if r['working_poi']['tf']!='SESSION']
   origins+=list(evidence(q))
   # Same direction + head produces the same M15 retest plan. Keep one valid origin.
   for z in origins:
    a=dict(q,working_poi=z)
    if z['tf']!='1d' and reaction_status(a,h['15m'],idx['15m'])=='earlier_deeper_extreme':continue
    if not any((o['touch_at'],o['direction'])==(q['touch_at'],q['direction']) for o in out[t]):out[t].append(a)
    break
 return out
if __name__=='__main__':
 import multiprocessing as mp
 events=groups();print('groups',len(events),flush=True)
 with mp.get_context('fork').Pool(5) as pool,open(sys.argv[1],'w') as f:
  for i,plans in enumerate(pool.imap(calc,events.items(),chunksize=8)):
   if i%250==0:print(i,flush=True)
   for p in plans:print(json.dumps(p),file=f)
