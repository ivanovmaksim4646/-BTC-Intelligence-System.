"""Reconcile archives; inspect occupancy, POI/IB and OHLC momentum at original signal times.
No new trade selection or live imports.
"""
from collections import Counter,defaultdict
import json
from pathlib import Path
from replan39 import Context,STEPS,momentum
from context39 import report

def occupancy(archive):
    rows=archive['rows']; blocked=archive['blocked']
    counts=Counter();episodes=defaultdict(set)
    for t,g,m,ep,why in blocked:
        if why!='occupied':continue
        matched=[p for p in rows if p['plan']['entry_close_utc']<=t<
             (p.get('closed_at') or p.get('cancelled_at') or p['last_processed']+300)]
        if len(matched)!=1:counts['unmatched']+=1;continue
        p=matched[0]
        phase='open' if p.get('fill_bar',10**30)<t else 'pending'
        counts[phase]+=1;episodes[phase].add(ep)
    return dict(blocked_records=dict(counts),unique_episode_counts={k:len(v) for k,v in episodes.items()},
                unique_union=len(set.union(set(),*episodes.values())))

def feature_summary(h,archive):
    ctx=Context(h);rows=archive['rows'];features=[]
    grouped=defaultdict(list)
    for r in rows:
        t=r['plan']['entry_close_utc'];d=r['direction'];seq=ctx.prefix('5m',t,1)
        if not seq:continue
        info=report(ctx,t,seq[-1]['c'],visits=False)
        features.append(dict(id=r['id'],status=r['status'],context=info))
        if r['status'] not in ('win','loss','be'):continue
        for tf in ('1h','4h'):
            m=info['timeframes'][tf]['momentum']
            if m and m['range_ratio'] is not None:
                # Fixed descriptive thresholds, not a direction or strategy.
                group='compression' if m['range_ratio']<=.75 else 'expansion' if m['range_ratio']>=1.25 else 'middle'
                grouped[(tf,group)].append(r)
                group='low_efficiency' if m['efficiency']<=.25 else 'high_efficiency' if m['efficiency']>=.65 else 'middle_efficiency'
                grouped[(tf,group)].append(r)
    return {f'{tf}:{g}':dict(n=len(v),wins=sum(r['status']=='win' for r in v),net_R=sum(r['r_multiple'] for r in v))
            for (tf,g),v in grouped.items()}, features

if __name__=='__main__':
    import sys
    h=json.loads(Path(sys.argv[1]).read_text());archive=json.loads(Path(sys.argv[2]).read_text())
    features,detail=feature_summary(h,archive)
    out=dict(occupancy=occupancy(archive),features=features,absorption='unavailable_from_OHLC',trade_permission=False)
    print(json.dumps(out,indent=2))
    Path(sys.argv[3]).write_text(json.dumps(dict(summary=out,observations=detail),indent=2))
