from src.tda26 import *
from src import entry27
import csv
h=json.load(open('history26.json'));c=json.load(open('control.json'))
start,end=map(base.utc_date,(base.START,base.END))
for tf,v in h.items():
 assert hashlib.sha256(json.dumps(v,separators=(',',':'),sort_keys=True).encode()).hexdigest()==c['history'][tf]['sha256']
def deviations(path):
 return [p for vs in json.load(open(path)).values() for p in vs]
olddev=deviations("dev28.json")
extended=deviations("dev30.json")
extended+=deviations("devW.json")
plans=list(map(json.loads,open('plans28.jsonl')))
key=[p for p in plans if p["origin_poi"]["tf"]=="KEY"]
scan=list(map(json.loads,open("scan30.jsonl")))
base13={p["entry_close_utc"]:p for p in (x["base"] for x in scan)}
assert len(base13)==len(scan)
def eligible(p):
 return p["poi_kind"]=="IFVG" or p["model"]=="SESSION_SWEEP_M15_SHIFT"
legacy=[p for p in base13.values() if eligible(p)]
adjusted=[x["eligible"] for x in scan if x["eligible"]]
near=[x["near"] for x in scan if x["near"]]
fallback=[x["eligible"] or x["base"] for x in scan]
from bisect import bisect_left
bars=h['5m'];times=[b['t'] for b in bars]
cache={}
def path(p):
 t=p['entry_close_utc']
 now=base.now_at(t)
 preview=dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,generated_at_utc=now.isoformat(),decision=p['direction'].upper(),paper_signal=p)
 r=base.admit(preview,[],now,enabled=True)
 if not r:return None
 if r["eligible_from"]>times[-1]:return r,end
 i=bisect_left(times,r['eligible_from'])
 for j in range(i,len(bars)):
  r=advance(r,bars[max(0,j-359):j+1],base.now_at(times[j]+300))
  if r['status'] not in ('pending','open'):break
 return r,times[j]+300
def replay29(name,stream):
 stats=Counter()
 by=defaultdict(list)
 for p in stream:by[p['entry_close_utc']].append(p)
 eq=peak=1000.;dd=gain=loss=0;free=0;seen=set();taken=set();rows=[]
 for t,opts in sorted(by.items()):
  if t<free:
   stats["busy_times"]+=1
   continue
  if t in base13 and base13[t] in opts:p=base13[t]
  else:
   opts=[o for o in opts if (o['direction'],o.get('extreme_open',o.get('qm_head'))) not in taken]
   if not opts or len({o['direction'] for o in opts})!=1:continue
   if name=='26':p=min(opts,key=lambda o:(o['shift_tf']!='1h',abs(o['take_profit']-o['entry']),-o['poi_available_at']))
   else:p=min(opts,key=lambda o:('range_bounds' not in o,-len(set(o.get('tags',[]))),bool(o.get('ib_veto')),-o['shift_close_utc'],abs(o['take_profit']-o['entry']),-o['poi_available_at']))
  if p["episode_id"] in seen:
   stats["repeat_times"]+=1
   continue
  k=json.dumps(p,sort_keys=True)
  if k not in cache:cache[k]=path(p)
  if not cache[k]:continue
  r,free=cache[k]
  seen.add(p['episode_id'])
  if p is not base13.get(t):taken.add((p['direction'],p.get('extreme_open',p.get('qm_head'))))
  pnl=eq*r.get('pnl_usd',0)/1000
  stats[r.get('cancel_reason',r['status'])]+=1
  rows.append(dict(r,range_tf=p.get('range_tf'),range_bounds=p.get('range_bounds'),pnl_usd=pnl,risk_usd=r['risk_usd']*eq/1000,quantity_btc=r['quantity_btc']*eq/1000))
  eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
  gain+=max(0,pnl);loss-=min(0,pnl)
 if name=="13":
  ref=json.load(open({'13':'control','26':'combined','28':'full-all28'}[name]+'.json'))
  assert [(r['id'],r['status']) for r in rows]==[(r['id'],r['status']) for r in ref['journal']],name
  assert abs(eq-ref['stats']['equity_usd'])<1e-6
 closed=[r for r in rows if r['status'] in ('win','loss','be')]
 win=sum(r['status']=='win' for r in closed)
 halves=[sum(r['r_multiple'] for r in closed if (r['closed_at']<base.utc_date('2026-06-10'))==flag) for flag in (True,False)]
 res=dict(orders=len(rows),closed=len(closed),wins=win,wr=100*win/len(closed) if closed else None,pnl=eq/10-100,dd=dd,pf=gain/loss if loss else None,first_R=halves[0],second_R=halves[1],unclear=sum(r['status'].startswith('censored') for r in rows))
 print(name,*[round(x,3) if x!=None else '-' for x in res.values()],flush=True)
 Path('out30').mkdir(exist_ok=True)
 Path('out30/'+name+'.json').write_text(json.dumps(rows))
 print(dict(stats))
 return dict(res,**stats)

# Retain original priority and reject stale/duplicate episodes.
core=legacy+key+extended
reserved={p['entry_close_utc'] for p in core}
def extra_ok(p):
 if p['origin_poi']['tf'] not in ('1h','4h','1d') or p.get('ib_veto'):return False
 if p['entry_close_utc'] in reserved:return False
 e,s,t=(p[k] for k in ('entry','stop_loss','take_profit'))
 fee=e*p['cost_bps']/10000
 return (abs(t-e)-fee)>=2*(abs(e-s)+fee) and (s<e<t if p['direction']=='long' else t<e<s)
extra=[p for p in plans if extra_ok(p)]
confirmed=[p for p in extra if any(tag.startswith('context24_') for tag in p['tags'])]
print('COVERAGE',len(plans),len(key),len(extra),len(confirmed),Counter(p['origin_poi']['tf'] for p in extra))
groups={'control32':core,'context33':core+confirmed,'coverage33':core+extra}
results={n:replay29(n,s) for n,s in groups.items()}
ref=results['control32']
assert (ref['orders'],ref['closed'],ref['wins'])==(97,34,19) and abs(ref['pnl']-27.97064270141081)<1e-7
def closed_ids(name):
 return {r['id']:r['status'] for r in json.load(open('out30/'+name+'.json')) if r['status'] in ('win','loss','be')}
old=closed_ids('control32')
for n in groups:
 new=closed_ids(n)
 print('DELTA',n,'added',Counter(new[k] for k in new.keys()-old.keys()),'lost',Counter(old[k] for k in old.keys()-new.keys()))
Path('out30/summary.json').write_text(json.dumps(results,indent=2))
