import json,bisect
from collections import Counter
history=json.load(open('history26.json'))['15m']
ts=[x['t'] for x in history]
plans=list(map(json.loads,open('plans28.jsonl')))
for name in ['Breaker','Rejection']:
 rows=json.load(open('out29/13+'+name+'.json'))
 counts=Counter()
 for r in rows:
  if r['model']!='TDA28' or r['status'] not in ('win','loss','be'):continue
  options=[p for p in plans if p['entry_close_utc']==r['eligible_from']-300 and p['episode_id']==r['episode_id'] and p['entry']==r['entry'] and p['stop_loss']==r['stop_loss'] and p['take_profit']==r['take_profit'] and p['origin_poi']['kind']==name]
  keys=set()
  for p in options:
   z=p['origin_poi']
   before=history[bisect.bisect_left(ts,z['available_at']):bisect.bisect_left(ts,p['qm_head'])]
   if z['available_at']<ts[0]:keys.add('missing');continue
   hit=[x['l']<=z['high'] and x['h']>=z['low'] for x in before]
   keys.add('prior_separate_visit' if any(a and not b for a,b in zip(hit,hit[1:])) else 'no_prior_separate_visit')
  assert keys
  counts[next(iter(keys)) if len(keys)==1 else 'ambiguous',r['status']]+=1
 print(name,counts)
