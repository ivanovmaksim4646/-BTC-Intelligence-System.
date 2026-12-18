import csv,json,sys
from collections import Counter
for name in sys.argv[1:]:
 rows=json.load(open('out29/'+name+'.json'))
 cols='id issued_at_utc model poi_kind direction entry stop_loss take_profit fill_bar closed_at status exit_price exit_reason cancel_reason r_multiple pnl_usd'.split()
 with open(name+'.csv','w') as f:
  w=csv.writer(f);w.writerow(cols)
  for r in rows:w.writerow([r.get(k,'') for k in cols])
 closed=[r for r in rows if r.get('r_multiple')!=None]
 print(name,Counter((r['model'],r['status']) for r in closed),Counter(r['exit_reason'] for r in closed))
 print('best',sorted([round(x['r_multiple'],2) for x in closed])[-3:])
 for d in ['long','short']:
  g=[r for r in closed if r['direction']==d]
  print(d,len(g),round(sum(r['r_multiple'] for r in g),2))
