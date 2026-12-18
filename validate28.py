import json,csv,sys
from collections import Counter
import datetime as dt
from pathlib import Path
for name in ['full-check','full-all','full-strict','legacy-all','legacy-strict']:
 path=Path(name+'28.json')
 if not path.exists():continue
 a=json.loads(path.read_text());rows=a['journal'];closed=[r for r in rows if r['status'] in ['win','loss','be']]
 assert len(set(r['id'] for r in rows))==len(rows)
 eq=peak=1000;dd=0;gain=loss=0
 for r in closed:
  d=1 if r['direction']=='long' else -1
  e=r['entry'];fee=e*.0014
  qty=min(eq*.01/(abs(e-r['stop_loss'])+fee),5*eq/e)
  pnl=qty*((r['exit_price']-e)*d-fee)
  assert abs(pnl-r['pnl_usd'])<1e-6,(r['id'],pnl,r['pnl_usd'])
  gain+=max(pnl,0);loss-=min(pnl,0)
  eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
 assert abs(eq-a['stats']['equity_usd'])<1e-6 and abs(dd-a['closed_equity_drawdown_pct'])<1e-6
 print(name,len(rows),len(closed),round(eq/10-100,3),round(dd,2),round(gain/loss,3),Counter((r['model'],r['status']) for r in closed))
 if name=='full-all':
  print('origins',Counter((r.get('origin_poi',{}).get('kind'),r['status']) for r in closed))
  print('halves',[(len(g),round(sum(r['pnl_usd'] for r in g),2)) for g in [[r for r in closed if (r['closed_at']<dt.datetime(2026,6,10,tzinfo=dt.timezone.utc).timestamp())==v] for v in [True,False]]])
  cols='id issued_at_utc model direction poi_kind entry stop_loss take_profit status risk_usd quantity_btc fill_bar closed_at exit_price exit_reason cancel_reason pnl_usd r_multiple'.split()
  with open('BTC-28.csv','w') as f:
   w=csv.writer(f);w.writerow(cols+['origin','tags','ib_veto'])
   for r in rows:w.writerow([r.get(k,'') for k in cols]+[r.get('origin_poi',{}).get('kind',''),'|'.join(r.get('tags',[])),'|'.join(r.get('ib_veto',[]))])
