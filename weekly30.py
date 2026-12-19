"""Weekly UTC context reconstructed strictly from completed H4 candles."""
from src.impulse_extreme_replay import filtered,confirmed_pivots
from bisect import bisect_right
W=604800
def weeks(rows):
 for i,x in enumerate(rows):
  t=x['t']
  if (t-345600)%W:continue
  block=rows[i:i+42]
  if [v['t'] for v in block]!=list(range(t,t+W,14400)):continue
  yield dict(t=t,o=x['o'],c=block[-1]['c'],h=max(v['h'] for v in block),l=min(v['l'] for v in block))
class Weekly:
 def __init__(self,h):
  self.rows=list(weeks(h['4h']))
  self.ends=[x['t']+W for x in self.rows]
  self.data=[None]
  for j in range(1,len(self.rows)+1):
   bars=self.rows[:j]
   at=self.ends[j-1]
   high,low=[confirmed_pivots(bars,W,d,at) for d in ('long','short')]
   trend="unknown"
   if min(len(high),len(low))>=2:
    changes=[a[-1]['level']-a[-2]['level'] for a in (high,low)]
    trend='up' if min(changes)>0 else 'down' if max(changes)<0 else 'mixed'
   self.data.append(dict(end=at,trend=trend,prev_high=bars[-1]['h'],prev_low=bars[-1]['l'],ranges=filtered(bars,W,at)))
 def context(self,t):
  return self.data[bisect_right(self.ends,t)]
if __name__=="__main__":
 import json
 a=Weekly(json.load(open("history26.json")))
 print(len(a.rows),a.ends[0],a.ends[-1],sum(bool(d['ranges']) for d in a.data[1:]))
 print(a.data[-1])
