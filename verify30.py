import json,datetime,math
from weekly30 import Weekly,weeks,W
from pathlib import Path
w=Weekly(json.load(open("history26.json")))
for j,t in enumerate(w.ends):
 assert w.context(t-1)==w.data[j] and w.context(t)==w.data[j+1]
 assert all(b["confirmed_at"]<=t for b in w.context(t)["ranges"])
assert not list(weeks([dict(t=345600+14400*j) for j in range(41)]))
for name,metrics in json.load(open("out30/summary.json")).items():
 rows=json.load(open("out30/"+name+".json"))
 eq=peak=1000
 dd=win=loss=closed=0
 seen=set()
 for r in rows:
  assert r['episode_id'] not in seen
  seen.add(r['episode_id'])
  at=int(datetime.datetime.fromisoformat(r['issued_at_utc']).timestamp())-120
  assert r["eligible_from"]==at+300
  e,s,t=r["entry"],r["stop_loss"],r["take_profit"]
  assert abs(t-e)-e*.0014>=2*(abs(e-s)+e*.0014)-1e-8
  assert r["risk_usd"]<=eq*.01+1e-8 and r["quantity_btc"]*e<=5*eq+1e-7
  if r['status'] not in ('win','loss','be'):continue
  assert r["eligible_from"]<=r["fill_bar"]<r["closed_at"]
  pnl=r["quantity_btc"]*((r["exit_price"]-e)*(1 if r["direction"]=="long" else -1)-e*.0014)
  assert abs(pnl-r["pnl_usd"])<1e-6
  eq+=pnl
  peak=max(peak,eq)
  dd=max(dd,100*(peak-eq)/peak)
  win+=max(pnl,0)
  loss-=min(pnl,0)
  closed+=1
 assert closed==metrics["closed"] and abs(eq/10-100-metrics['pnl'])<1e-7
 assert abs(dd-metrics['dd'])<1e-7 and abs(win/loss-metrics['pf'])<1e-7
 print(name,"OK")
