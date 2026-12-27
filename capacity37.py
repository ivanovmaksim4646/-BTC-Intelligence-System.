"""Research-only capacity replay. Outcomes are released at their actual close.
No changes to live journal, setup selection, costs, or stop management.
"""
import json
from collections import defaultdict, Counter
from pathlib import Path
from study37 import trial, priority, head
from replan39 import stream_from, metrics

def replay(stream,h,capacity,cache,unlimited=False):
    bars=h['5m']; times=[b['t'] for b in bars]
    by=defaultdict(list)
    for p in stream:by[p['entry_close_utc']].append(p)
    equity=1000.; active=[]; rows=[]; seen=set(); taken=set(); blocked=Counter()
    def settle(t):
        nonlocal equity,active
        ready=sorted((x for x in active if x[0]<=t),key=lambda x:x[0])
        for _,r in ready:
            equity+=r.get('pnl_usd',0)
            rows.append(r)
        active=[x for x in active if x[0]>t]
    for t,opts in sorted(by.items()):
        settle(t)
        if not unlimited and len(active)>=capacity:
            blocked['occupied']+=len(opts);continue
        p=next((x for x in opts if x['group37']=='core_struct'),None)
        if p is None:
            v=[x for x in opts if head(x) not in taken]
            blocked['same_head']+=len(opts)-len(v)
            if len({x['direction'] for x in v})!=1:
                blocked['conflict']+=len(v);continue
            p=min(v,key=priority);opts=v
        blocked['priority']+=len(opts)-1
        if p['episode_id'] in seen:
            blocked['repeat']+=1;continue
        if not unlimited and any(r['direction']!=p['direction'] for _,r in active):
            blocked['opposite_direction']+=1;continue
        key=json.dumps(p,sort_keys=True)
        if key not in cache:cache[key]=trial(p,bars,times,True)
        item=cache[key]
        if not item:
            blocked['admission']+=1;continue
        r,until=item
        r=dict(r,plan=p)
        # 1% equity risk and 5x gross reserved leverage spread across slots.
        # Unlimited is a diagnostic count only and has no portfolio sizing.
        scale=1 if unlimited else min(equity/1000/capacity,
            (equity*.01-sum(x['risk_usd'] for _,x in active))/r['risk_usd'],
            (equity*5-sum(x['quantity_btc']*x['entry'] for _,x in active))/(r['quantity_btc']*r['entry']))
        if scale<=0:
            blocked['risk_cap']+=1;continue
        for k in ('quantity_btc','risk_usd','pnl_usd'):
            if k in r:r[k]*=scale
        seen.add(p['episode_id'])
        if p['group37']!='core_struct':taken.add(head(p))
        active.append((until,r))
    settle(float('inf'))
    assert len(rows)+sum(blocked.values())==len(stream)
    result=metrics(rows);result['blocked']=dict(blocked)
    return result,rows

if __name__=='__main__':
    import sys
    h=json.loads(Path(sys.argv[1]).read_text())
    stream=stream_from(sys.argv[2])
    ref=json.loads(Path(sys.argv[3]).read_text())['rows']
    cache={};out={}
    for n in [1,2,3,None]:
        result,rows=replay(stream,h,n or 1,cache,unlimited=n is None)
        if n==1:assert [(x['id'],x['status']) for x in rows]==[(x['id'],x['status']) for x in ref]
        if n is None:
            result={k:result[k] for k in ('orders','closed','wins','wr','statuses','blocked')}
        out[str(n)]=result
        print(n,result,flush=True)
    Path(sys.argv[4]).write_text(json.dumps(out,indent=2))
