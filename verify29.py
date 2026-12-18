from pathlib import Path
import json,csv,datetime
for src in ('summary29.csv','fresh29.csv'):
 for a in csv.DictReader(open(src)):
  n=a['model'];rows=json.load(open('out29/'+n+'.json'))
  eq=peak=1000; gain=loss=dd=0;free=0;keys=set();closed=0
  for x in rows:
   decision=int(datetime.datetime.fromisoformat(x['issued_at_utc']).timestamp())-120
   assert decision>=free and decision+300==x['eligible_from']
   assert x['episode_id'] not in keys
   keys.add(x['episode_id'])
   free=x['last_processed']+300
   if x['status'] not in ('win','loss','be'):continue
   assert x['eligible_from']<=x['fill_bar']<x['closed_at']
   closed+=1
   e=x['entry']; cost=e*.0014
   q=min(eq*.01/(abs(e-x['stop_loss'])+cost),eq*5/e)
   pnl=q*((x['exit_price']-e)*(1 if x['direction']=='long' else -1)-cost)
   assert abs(pnl-x['pnl_usd'])<1e-6
   gain+=max(0,pnl);loss-=min(0,pnl)
   eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
  assert abs(float(a['dd'])-dd)<1e-7 and abs(eq/10-100-float(a['pnl']))<1e-7 and closed==int(a['closed'])
  if loss:assert abs(gain/loss-float(a['pf']))<1e-7
  if n.startswith('fresh'):
   print(n,closed,sum(r['status']=='cancelled' for r in rows),sum(r['status']=='open' for r in rows))
 print(src,'verified')
