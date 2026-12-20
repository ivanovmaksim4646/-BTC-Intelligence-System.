from unittest.mock import patch
import dev30 as engine
checks=set()
from dev30 import *
import csv,datetime
rows=list(csv.DictReader(open("h4.csv")))
sig=[r for v in json.load(open("dev30.json")).values() for r in v if r["range_tf"]=="4h"]
matched=set()
for r in sig:
 b=dict(low=r['range_bounds'][0],high=r['range_bounds'][1])
 for row in rows:
  if float(row['low'])!=b['low'] or float(row['high'])!=b['high'] or row['direction']!=r['direction']:continue
  ev=episodes(dict(b,confirmed_at=int(row['confirmed'])),h['15m'],900,r['entry_close_utc'])['current']
  if ev and ev['sweep_open']==datetime.datetime.fromisoformat(row['utc']).timestamp():
   matched.add((row['utc'],row['direction']))
print(matched)
bytime=defaultdict(list)
for row in rows:
 bytime[int(datetime.datetime.fromisoformat(row['utc']).timestamp()),row['direction']].append(row)
qm=set()
withzone=set()
for tf,step in [('15m',900),('1h',3600)]:
 for q in shifts(h[tf],step):
  at=q['shift_close']
  if not start<=at<end:continue
  d=q['direction']
  stop=bisect.bisect_left(ts['15m'],at)
  m=h['15m'][max(0,stop-5760):stop]
  heads=[x for x in m if q['head_open']<=x['t']<q['head_open']+step and x['l' if d=='long' else 'h']==q['head']]
  if len(heads)!=1:continue
  t=heads[0]['t']
  for (stamp,side),rr in bytime.items():
   if side!=d or not m[0]['t']<=stamp<=t:continue
   for r in rr:
    b=dict(low=float(r['low']),high=float(r['high']),confirmed_at=int(r['confirmed']))
    if b['confirmed_at']<m[0]['t']:continue
    ev=episodes(b,m,900,at)['current']
    if ev and ev['sweep_open']==stamp and ev['extreme_open']==t and ev['direction']==side:
     qm.add((stamp,d))
     j=bisect.bisect_left(ts[tf],at)
     seq=h[tf][j-299:j]
     if any(q['head_open']<z['available_at']<=at and (z['kind']=='IFVG' or z['available_at']==at) for p in (prior_poi_zones,ob_zones) for z in p(seq,step,at,d)):withzone.add((stamp,d));checks.add((step,at))
print(len(bytime),len(qm),len(withzone),len(matched))
assert all((int(datetime.datetime.fromisoformat(x).timestamp()),d) in withzone for x,d in matched)
def subset(seq,step):
 for q in shifts(seq,step):
  if (step,q['shift_close']) in checks:yield q
trace=defaultdict(list)
def assess(event,z,m,btc):
 a=assess_zone(event,z,m,btc=btc)
 if event['range_tf']=='4h':
  trace[event['episode']['sweep_open'],event['shift']['direction']].append(a)
 return a
priorstage={}
def select_log(pool):
 status,chosen=select(pool)
 for rec,_ in pool:
  e=rec['episode']
  if status=='ambiguous' or chosen!=(rec['bounds']['low'],rec['bounds']['high']):
   priorstage.setdefault((e['sweep_open'],e['direction']),'ambiguous_or_other_bounds')
 return status,chosen
external=det.external_poi_evidence
def external_log(context,steps,b,e):
 result=external(context,steps,b,e)
 if not result:priorstage[e['sweep_open'],e['direction']]='missing_external_POI'
 return result
with patch.object(engine,'select',select_log),patch.object(det,'external_poi_evidence',external_log),patch.object(engine,'shifts',subset),patch.object(engine,'assess_zone',assess):
 engine.generate(h,start,end,audit_h4=True)
audit=[]
for k in sorted(bytime):
 a=trace[k]
 reasons=sorted(set(r for x in a for r in x['reasons']))
 if k not in qm:status='no_matching_QM'
 elif k not in withzone:status='no_zone'
 elif (datetime.datetime.fromtimestamp(k[0],datetime.timezone.utc).isoformat(),k[1]) in matched:status='plan'
 elif not a:status=priorstage.get(k,'before_geometry')
 elif any(set(x['reasons']) & {'shift_inside_fta','limit_inside_fta'} for x in a):
  status='FTA_only_candidate' if any(x['reasons'] and set(x['reasons']) <= {'shift_inside_fta','limit_inside_fta'} for x in a) else 'FTA_mixed'
 else:status='geometry'
 audit.append([datetime.datetime.fromtimestamp(k[0],datetime.timezone.utc).isoformat(),k[1],status,'|'.join(reasons)])
print(Counter(x[2] for x in audit))
print(Counter(x[3] for x in audit if x[2]=='geometry'))
with open('funnel31.csv','w') as f:
 w=csv.writer(f);w.writerow(['utc','direction','stage','all_zone_reasons']);w.writerows(audit)
