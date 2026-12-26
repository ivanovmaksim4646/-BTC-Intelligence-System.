"""Global context monitor. Read-only research; no trading or delivery calls.
A hierarchy report is explicitly distinct from a new order hypothesis.
"""
from collections import Counter
import json
from pathlib import Path
from src.impulse_extreme_replay import filtered
from src.range_visits import observe,zones as range_zones
from src.okx_tda23_inside_context import patterns
from src.okx_entry_evidence_gate_v1 import confirmed_pivots,prior_poi_zones
from replan39 import Context,STEPS,momentum,mother_event

def accepted_outside(b,seq):
    prior=0
    for z in seq:
        if z['t']<b['confirmed_at']:continue
        side=1 if z['l']>b['high'] else -1 if z['h']<b['low'] else 0
        if side and side==prior:return True
        prior=side
    return False

def principal(bounds,seq):
    # Parent survives nested boxes; multiple incomparable parents are unknown.
    distinct={}
    for b in bounds:
        if accepted_outside(b,seq):continue
        key=(b['low'],b['high'])
        if key not in distinct or b['confirmed_at']<distinct[key]['confirmed_at']:distinct[key]=b
    options=list(distinct.values())
    parents=[a for a in options if not any(b['low']<=a['low']<a['high']<=b['high'] and
        (a['low'],a['high'])!=(b['low'],b['high']) for b in options)]
    return parents[0] if len(parents)==1 else None,len(parents)

def inside_state(seq,step,t):
    # Use original mother; nested candles keep its bounds.
    p=patterns(seq,step)
    if not p:return {'state':'not_observed'}
    m=p[-1];sub=[b for b in seq if b['t']>=m.formed]
    sides=set()
    for b in sub:
        if b['l']<m.low:sides.add('low')
        if b['h']>m.high:sides.add('high')
    if len(sides)>1:state='both_edges_taken'
    elif not sides:state='inside_active'
    else:state='single_edge_reclaim' if m.low<=seq[-1]['c']<=m.high else 'outside'
    return dict(state=state,mother_low=m.low,mother_high=m.high,formed=m.formed,sides=sorted(sides))

def liquidity(seq,step,t):
    q={}
    for d,key in [('long','h'),('short','l')]:
        p=confirmed_pivots(seq,step,d,t)
        q[d]=[x for x in p if not any((b[key]>=x['level'] if d=='long' else b[key]<=x['level']) for b in seq if b['t']>x['pivot_at'])]
    return q

def report(ctx,t,price, *, visits=True):
    out={}
    for tf in ('1w','1d','4h','1h','15m'):
        step=STEPS[tf];seq=ctx.prefix(tf,t,100)
        if len(seq)<12:out[tf]={'status':'insufficient_history'};continue
        hi=confirmed_pivots(seq,step,'long',t);lo=confirmed_pivots(seq,step,'short',t)
        trend='unknown'
        if len(hi)>=2 and len(lo)>=2:
            signs=[a[-1]['level']-a[-2]['level'] for a in (hi,lo)]
            trend='up' if min(signs)>0 else 'down' if max(signs)<0 else 'mixed'
        d=dict(trend=trend,inside=inside_state(seq,step,t),latest_pair=mother_event(*seq[-2:]),
               liquidity=liquidity(seq,step,t),momentum=momentum(seq),status='context_only')
        if tf=='15m':
            out[tf]=d;continue
        b,n=principal(filtered(seq,step,t),seq)
        d['range']={'status':'ambiguous' if n>1 else 'unconfirmed'}
        if b:
            d['range']=dict(status='parent_hypothesis',bounds=b,price_fraction=(price-b['low'])/(b['high']-b['low']),
                   outside='above' if price>b['high'] else 'below' if price<b['low'] else None)
            # M15 visit history is sufficient only when complete from B's close.
            # Do not generate retroactive touches before the range was confirmed.
            if visits:
                first=b['first_opposite']+step
                m=ctx.between('15m',first,t//900*900)
                if len(m)==(t//900*900-first)//900 and m:
                    f={k:ctx.prefix(k,t,60*86400//STEPS[k]) for k in ('1h','4h','1d')}
                    poi=list(range_zones(f,b,t//900*900))
                    # near POI visits are observational. No new entries authorized.
                    v=observe(b,step,m,t//900*900,poi)
                    d['range']['rotation']=v
                    d['range']['status']='alternating_visits_observed' if v['status']=='observing' and v['events'] else 'parent_hypothesis'
                else:d['range']['rotation']={'status':'history_unverified'}
        out[tf]=d
    return {'asof':t,'venue':'OKX BTC-USDT-SWAP','price':price,'timeframes':out,
        'permission_to_trade':False,'absorption':'requires synchronized complete delta/CVD and price'}

def actual(snapshot):
    frames={k:v['bars'] for k,v in snapshot['timeframes'].items()}
    ctx=Context({k:frames[k] for k in ('5m','15m','1h','4h')})
    for k in ('1d','1w'):
        ctx.h[k]=frames[k];ctx.times[k]=[b['t'] for b in frames[k]]
    t=frames['5m'][-1]['t']+300
    price=frames['5m'][-1]['c']
    d=report(ctx,t,price,visits=True)
    for k in ('1h','4h','1d','1w'):
        s=STEPS[k]
        d['timeframes'][k]['short_poi_hypotheses']=[z for z in prior_poi_zones(ctx.prefix(k,t,100),s,t,'short') if price<z['low']<50000]
    return d

if __name__=='__main__':
    import sys
    d=actual(json.loads(Path(sys.argv[1]).read_text()))
    print(json.dumps(d,indent=2))
