"""Count H4 boundary excursions without requiring a QM or an entry zone."""
from dev30 import h,start,end,ts,filtered,sequence,range_check,bisect,json,Path,Counter
seen=set()
events=[]
m=h['15m']
for j,x in enumerate(h['4h']):
 t=x['t']+14400
 if not start<=t<end:continue
 bars=h['4h'][max(0,j-359):j+1]
 ranges=filtered(bars,14400,t)
 i=bisect.bisect_left(ts['15m'],t)
 for b in ranges:
  seen.add((b['low'],b['high'],b['impulse_end'],b['first_opposite']))
  for k in range(i,min(i+16,len(m))):
   v=m[k]
   low=v['l']<b['low']
   high=v['h']>b['high']
   if low==high or not k:continue
   prev=m[k-1]
   if prev['l']<b['low'] or prev['h']>b['high']:continue
   d='long' if low else 'short'
   left=bisect.bisect_left(ts['15m'],b['first_opposite'])
   order=sequence(b,14400,m[left:k+1],v['t'],d)
   status=range_check(b,bars,14400,v['t'])
   events.append(dict(t=v['t'],direction=d,low=b['low'],high=b['high'],order=order,status=status,confirmed=b['confirmed_at']))
def count(rows):return len({(e['t'],e['direction']) for e in rows})
valid=[e for e in events if e['status']=='ok']
exact=[e for e in valid if e['order']=='ok']
print(len(seen),count(events),count(valid),count(exact),len(set(e['t']//14400 for e in exact)))
Path('auditH4.json').write_text(json.dumps(events))
