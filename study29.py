from src.tda26 import *
from src import entry27
import csv
h=json.load(open('history26.json'));c=json.load(open('control.json'))
start,end=map(base.utc_date,(base.START,base.END))
for tf,v in h.items():
 assert hashlib.sha256(json.dumps(v,separators=(',',':'),sort_keys=True).encode()).hexdigest()==c['history'][tf]['sha256']
base13={}
for r in c['journal']:
 t=int(dt.datetime.fromisoformat(r['issued_at_utc']).timestamp())-base.LATENCY
 base13[t]=dict(entry_close_utc=t,**{k:r[k] for k in ('direction','entry','stop_loss','take_profit','cost_bps','paper_only','episode_id','model','shift_close_utc','poi_kind','management','fta','fta_kind') if k in r})
dev={int(k):v for k,v in json.load(open('dev28.json')).items()}
from bisect import bisect_left
old=[p for vs in json.load(open('events26.json'))['events'].values() for p in vs]
new=[p for vs in dev.values() for p in vs]
plans=list(map(json.loads,open('plans28.jsonl')))
all13=list(base13.values())
groups={'13':all13}
for name in ['IFVG','FVG','OB','session']:
 def included(p):
  return (p['model'].startswith('SESSION') if name=='session' else p['poi_kind']==name)
 groups[name]=[p for p in all13 if included(p)]
 groups['without_'+name]=[p for p in all13 if not included(p)]
core=groups['IFVG']+[p for p in groups['session'] if p not in groups['IFVG']]
groups['core']=core
groups['26']=all13+old
groups['28']=all13+new+plans
mods={'corrected':new,'conservative':[p for p in old if 'CONSERVATIVE' in p['model']],'aggressive':[p for p in old if 'AGGRESSIVE' in p['model']]}
for tag in ['Breaker','Rejection','InsideBar','Fib_','H4_H1','POI_plus','context24','KEY','FVG','OB']:
 mods[tag]=[p for p in plans if (p['origin_poi']['tf']=='KEY' if tag=='KEY' else p['origin_poi']['kind']==tag if tag in ('OB','FVG') else any(a.startswith(tag) for a in p['tags']))]
for name,vs in mods.items():groups['13+'+name]=all13+vs
groups['core+conservative']=core+mods['conservative']
groups['core+corrected']=core+new
groups['core+old']=core+old
bars=h['5m'];times=[b['t'] for b in bars]
cache={}
def path(p):
 t=p['entry_close_utc']
 now=base.now_at(t)
 preview=dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,generated_at_utc=now.isoformat(),decision=p['direction'].upper(),paper_signal=p)
 r=base.admit(preview,[],now,enabled=True)
 if not r:return None
 i=bisect_left(times,r['eligible_from'])
 for j in range(i,len(bars)):
  r=advance(r,bars[max(0,j-359):j+1],base.now_at(times[j]+300))
  if r['status'] not in ('pending','open'):break
 return r,times[j]+300
def replay29(name,stream):
 by=defaultdict(list)
 for p in stream:by[p['entry_close_utc']].append(p)
 eq=peak=1000.;dd=gain=loss=0;free=0;seen=set();taken=set();rows=[]
 for t,opts in sorted(by.items()):
  if t<free:continue
  if t in base13 and base13[t] in opts:p=base13[t]
  else:
   opts=[o for o in opts if (o['direction'],o.get('extreme_open',o.get('qm_head'))) not in taken]
   if not opts or len({o['direction'] for o in opts})!=1:continue
   if name=='26':p=min(opts,key=lambda o:(o['shift_tf']!='1h',abs(o['take_profit']-o['entry']),-o['poi_available_at']))
   else:p=min(opts,key=lambda o:('range_bounds' not in o,-len(set(o.get('tags',[]))),bool(o.get('ib_veto')),-o['shift_close_utc'],abs(o['take_profit']-o['entry']),-o['poi_available_at']))
  if p['episode_id'] in seen:continue
  k=json.dumps(p,sort_keys=True)
  if k not in cache:cache[k]=path(p)
  if not cache[k]:continue
  r,free=cache[k]
  seen.add(p['episode_id'])
  if p is not base13.get(t):taken.add((p['direction'],p.get('extreme_open',p.get('qm_head'))))
  pnl=eq*r.get('pnl_usd',0)/1000
  rows.append(dict(r,pnl_usd=pnl,risk_usd=r['risk_usd']*eq/1000,quantity_btc=r['quantity_btc']*eq/1000))
  eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
  gain+=max(0,pnl);loss-=min(0,pnl)
 if name in ('13','26','28'):
  ref=json.load(open({'13':'control','26':'combined','28':'full-all28'}[name]+'.json'))
  assert [(r['id'],r['status']) for r in rows]==[(r['id'],r['status']) for r in ref['journal']],name
  assert abs(eq-ref['stats']['equity_usd'])<1e-6
 closed=[r for r in rows if r['status'] in ('win','loss','be')]
 win=sum(r['status']=='win' for r in closed)
 halves=[sum(r['r_multiple'] for r in closed if (r['closed_at']<base.utc_date('2026-06-10'))==flag) for flag in (True,False)]
 res=dict(orders=len(rows),closed=len(closed),wins=win,wr=100*win/len(closed) if closed else None,pnl=eq/10-100,dd=dd,pf=gain/loss if loss else None,first_R=halves[0],second_R=halves[1],unclear=sum(r['status'].startswith('censored') for r in rows))
 print(name,*[round(x,3) if x!=None else '-' for x in res.values()],flush=True)
 Path('out29').mkdir(exist_ok=True)
 Path('out29/'+name+'.json').write_text(json.dumps(rows))
 return res
fresh='--fresh' in sys.argv
if fresh:
 base13={p['entry_close_utc']:p for p in map(json.loads,open('scan29.jsonl'))}
 universe=list(base13.values())
 inv=[p for p in universe if p['poi_kind']=='IFVG']
 core=[p for p in universe if p['poi_kind']=='IFVG' or p['model']=='SESSION_SWEEP_M15_SHIFT']
 key=mods['KEY']
 groups={'fresh13':universe,'fresh_inv':inv,'fresh_core':core,'fresh_key':core+key,
         'fresh_new':core+key+new,'fresh_cons':core+key+mods['conservative'],
         'fresh_all_positive':core+key+old,'fresh_cons_no_key':core+mods['conservative'],
         'fresh_mtf_only':[p for p in inv if p['model']=='MTF_POI_QM_M15']}
results={n:replay29(n,s) for n,s in groups.items()}
if fresh:
 rows=json.load(open('out29/fresh13.json'))
 assert [(r['id'],r['status'],r['entry']) for r in rows]==[(r['id'],r['status'],r['entry']) for r in c['journal']]
 assert abs(results['fresh13']['pnl']-c['stats']['pnl_pct'])<1e-8
with open('fresh29.csv' if fresh else 'summary29.csv','w') as f:
 w=csv.writer(f);w.writerow(['model',*next(iter(results.values()))])
 for n,r in results.items():w.writerow([n,*r.values()])
