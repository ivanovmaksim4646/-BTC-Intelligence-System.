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
def run(mode,extra):
 rows=[];busy=Counter();bars=h['5m'];taken=set()
 for i,x in enumerate(bars):
  t=x['t']+300
  if not start<t<=end:continue
  if t not in base13 and t not in extra and (not rows or rows[-1]['status'] not in ('open','pending')):continue
  now=base.now_at(t)
  if rows and rows[-1]['status'] in ('open','pending'):
   rows[-1]=advance(rows[-1],bars[max(0,i-359):i+1],now)
   if rows[-1]['status'] in ('open','pending'):
    if t in base13:busy['baseline']+=1
    continue
  p=base13.get(t)
  if not p:
   opts=[o for o in extra.get(t,[]) if (o['direction'],o.get('extreme_open',o.get('qm_head'))) not in taken and (mode!='strict' or not o.get('ib_veto'))]
   if not opts or len({o['direction'] for o in opts})!=1:continue
   p=min(opts,key=lambda o:('range_bounds' not in o,-len(set(o.get('tags',[]))),bool(o.get('ib_veto')),-o['shift_close_utc'],abs(o['take_profit']-o['entry']),-o['poi_available_at']))
  preview=dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,generated_at_utc=now.isoformat(),decision=p['direction'].upper(),paper_signal=p)
  row=base.admit(preview,rows,now,enabled=True)
  if row:
   row.update({k:p[k] for k in ('range_tf','range_bounds','tags','ib_veto','origin_poi') if k in p})
   if t not in base13:taken.add((p['direction'],p.get('extreme_open',p.get('qm_head'))))
   rows.append(row)
 r=base.report(rows,start,end,mode,(end-start)//300,0,len(extra),busy)
 r.update(scope='Frozen #13 issued decisions + offline additional candidates. Not a full fresh rescan of #13.',skipped_active_m5=None,unique_qm_shifts=None)
 Path(('legacy-' if len(sys.argv)>2 else 'full-')+mode+'28.json').write_text(json.dumps(r,allow_nan=False))
 print(mode,r['stats'],r['profit_factor_usd'],r['closed_equity_drawdown_pct'],flush=True)
 return r
check=run('check',{})
assert check['stats']==c['stats'] and [(r['id'],r['status'],r.get('r_multiple')) for r in check['journal']]==[(r['id'],r['status'],r.get('r_multiple')) for r in c['journal']]
extra=defaultdict(list,dev)
for line in open(sys.argv[1]):
 p=json.loads(line);extra[p['entry_close_utc']].append(p)
if len(sys.argv)>2:
 for k,vs in json.load(open('events26.json'))['events'].items():
  extra[int(k)].extend(vs)
r=run('all',extra);run('strict',extra)
bars=h['5m'];index={v['t']:i for i,v in enumerate(bars)}
signals=[];pairs={}
for row in r['journal']:
 p={k:row[k] for k in ('id','direction','eligible_from','entry','stop_loss','take_profit','fta','management','cost_bps')}
 p['decision']=p['eligible_from']-300
 signals.append(p)
 l,m=[entry27.simulate(p,index[p['eligible_from']],bars,flag) for flag in (False,True)]
 assert l['status']==row['status'] and (l['status'] not in entry27.CLOSED or abs(l['r']-row['r_multiple'])<1e-8)
 pairs[p['id']]=(l,m)
for mode in ('limit','hybrid_fta','market'):
 stats,log=entry27.portfolio(signals,pairs,mode)
 print(mode,stats)
 if mode=='limit':assert abs(stats['pnl_pct']-r['stats']['pnl_pct'])<1e-7
print('model',[(k,v['wins'],v['losses'],v['total_r']) for k,v in r['by_model'].items()])
