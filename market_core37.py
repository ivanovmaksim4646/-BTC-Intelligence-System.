"""One fixed market-or-limit experiment on the #37 candidate stream."""
import json
from pathlib import Path
from bisect import bisect_left
from collections import Counter
import study37
from replan39 import stream_from,metrics
from study37 import base,fixed
old_trial=study37.trial
routes=Counter()
def trial(p,bars,times,cancel):
    t=p['entry_close_utc']; j=bisect_left(times,t)
    if j+1>=len(bars) or times[j]!=t or times[j+1]!=t+300:
        return old_trial(p,bars,times,cancel)
    prior,b=bars[j:j+2]
    s,tp,e=p['stop_loss'],p['take_profit'],b['o']
    long=p['direction']=='long'
    safe=(prior['l']>s and prior['h']<tp and s<e<p['fta']<=tp) if long else (prior['h']<s and prior['l']>tp and tp<=p['fta']<e<s)
    q=dict(p,entry=e,entry_mode='market_next_m5_open')
    r=base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
       generated_at_utc=base.now_at(t).isoformat(),decision=p['direction'].upper(),paper_signal=q),[],base.now_at(t),enabled=True) if safe else None
    if not r:
        out=old_trial(p,bars,times,cancel)
        if out:routes['limit']+=1
        return out
    assert r['eligible_from']==b['t']
    r.update(status='open',fill_bar=b['t'],entry_route='market',management=None)
    routes['market']+=1
    end=times[-1]+300
    for bar in bars[j+1:]:
        r=fixed(r,[bar])
        if r['status']!='open':
            end=bar['t']+300
            break
    return r,end
if __name__=='__main__':
    import sys
    h=json.loads(Path(sys.argv[1]).read_text());a=stream_from(sys.argv[2])
    ref=json.loads(Path(sys.argv[3]).read_text())['rows']
    bars=h['5m'];times=[b['t'] for b in bars]
    old,rows,_=study37.portfolio(a,bars,times,{})
    assert [(r['id'],r['status']) for r in rows]==[(r['id'],r['status']) for r in ref]
    study37.trial=trial
    try:
        stats,rows,_=study37.portfolio(a,bars,times,{})
    finally:study37.trial=old_trial
    print(json.dumps(dict(metrics=stats,route_counts=routes,by_route={route:metrics([r for r in rows if r.get('entry_route','limit')==route]) for route in ['market','limit']}),indent=2))
    Path(sys.argv[4]).write_text(json.dumps(dict(stats=stats,rows=rows,route_counts=routes),indent=2))
