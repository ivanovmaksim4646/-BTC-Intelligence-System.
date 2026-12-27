from replan39 import Context,stream_from,momentum
from study37 import portfolio
import json
h=json.load(open('../run26/history26.json'))
c=Context(h)
a=stream_from('primary')
def reject(p):
 s=c.prefix('1h',p['entry_close_utc'],25)
 if len(s)<25:return False
 m=momentum(s)
 return m['direction']==(-1 if p['direction']=='long' else 1) and m['efficiency']>=.65 and abs(s[-1]['c']-s[-4]['c'])>=abs(s[-4]['c']-s[-7]['c'])
b=h['5m']
cache={}
for i,v in enumerate([a,[p for p in a if not reject(p)]]):
 out,r,_=portfolio(v,b,[x['t'] for x in b],cache)
 print(len(v),out)
 for half in [0,1]:
  q=[x for x in r if x["status"] in ("win","loss","be") and (x["plan"]["entry_close_utc"]>=1749513600+31536000)==half];print(half,len(q),sum(x["r_multiple"] for x in q))
 if not i:assert [(x['id'],x['status']) for x in r]==[(x['id'],x['status']) for x in json.load(open('prev37/core37.json'))['rows']]
