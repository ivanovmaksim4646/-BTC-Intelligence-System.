"""V16 research-only local reaction and OB fallback; no future candles."""
from research.baseline import replay as b

def local_pivots(prior):
    """One-left/right local pivots confirmed before the current shift bar."""
    out=[]
    for a,m,z in zip(prior,prior[1:],prior[2:]):
        if not (a.t+900==m.t and m.t+900==z.t):continue
        hi=m.h>max(a.h,z.h);lo=m.l<min(a.l,z.l)
        if hi==lo:continue
        p=b.Pivot(1 if hi else -1,m.h if hi else m.l,m.t)
        if out and out[-1].side==p.side:
            if p.side*(p.px-out[-1].px)>0:out[-1]=p
        else:out.append(p)
    return out

def shift_ob(d,head,bar,prior,now):
    """Last opposite candle in the actual head-to-break leg.
    Only known after a valid shift. Earlier departure and untouched edge
    are checked causally; no arbitrary candle or RR-driven selection.
    """
    if d not in (-1,1) or now!=bar.t+900 or d*(bar.c-bar.o)<=0:return None
    leg=[x for x in prior if head.t<=x.t<bar.t]+[bar]
    if not leg or leg[0].t!=head.t or any(a.t+900!=z.t for a,z in zip(leg,leg[1:])):return None
    candidates=[i for i,x in enumerate(leg[:-1]) if d*(x.c-x.o)<0]
    if not candidates:return None
    i=candidates[-1];a=leg[i];entry=a.h if d==1 else a.l
    if d*(bar.c-entry)<=0 or min(d*a.l,d*a.h)<d*head.px:return None
    j=next((k for k in range(i+1,len(leg)) if d*(leg[k].c-entry)>0),None)
    if j is None:return None
    if any(d*((x.l if d==1 else x.h)-entry)<=0 for x in leg[j+1:]):return None
    q=b.Zone("OB",d,a.l,a.h,now)
    return q,dict(source_from=a.t,source_to=leg[j].t+900,head_t=head.t,shift_at=now,
                  entry=entry,zone_kind="OB",shift_confirmed_ob=True)
