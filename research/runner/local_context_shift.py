"""Local reversal within an already identified directional POI episode.
Independent from the external protected structure; no future candles.
A local shift requires a pre-confirmed neckline, a later swept head,
and the first closing break after that head. Internal breaks alone fail.
"""
from research.baseline import replay as b

def local_reversal(d,bar,prior,pivots,episode,*,max_age=10800):
    if d not in (-1,1) or not prior or episode>bar.t+900:return None
    for a,n,h in reversed(list(zip(pivots,pivots[1:],pivots[2:]))):
        if (a.side,n.side,h.side)!=(-d,d,-d):continue
        if not (a.t<n.t<h.t<bar.t and episode-900<=h.t and bar.t-h.t<=max_age):continue
        if d*(h.px-a.px)>=0 or d*(bar.c-n.px)<=0:continue
        after=[v for v in prior if h.t<v.t<bar.t]
        if not after or any(d*(v.c-n.px)>0 for v in after):continue
        if any(d*((v.l if d==1 else v.h)-h.px)<0 for v in after+[bar]):continue
        if d*(bar.c-bar.o)<=0:continue
        return dict(direction=d,pivot=n,head=h,shoulder=a,kind="local_qm_reversal",close=bar.t+900)
    return None

def reaction_reversal(d,bar,prior,pivots,episode):
    """For OF/IB, a post-POI local pullback break is sufficient.
    Unlike QM, no earlier shoulder sweep is required. The neckline must
    precede a later protecting extreme, and that extreme belongs to
    this POI contact episode. Never treat a repeated close as a shift.
    """
    for n,h in reversed(list(zip(pivots,pivots[1:]))):
        if (n.side,h.side)!=(d,-d):continue
        if not (n.t<h.t<bar.t and episode-900<=h.t and bar.t-h.t<=10800):continue
        if d*(bar.c-n.px)<=0 or d*(bar.c-bar.o)<=0:continue
        after=[v for v in prior if h.t<v.t<bar.t]
        if not after or any(d*(v.c-n.px)>0 for v in after):continue
        if any(d*((v.l if d==1 else v.h)-h.px)<0 for v in after+[bar]):continue
        return dict(direction=d,pivot=n,head=h,kind="local_poi_reversal",close=bar.t+900)
    return None

def self_test():
    p=b.Pivot; c=lambda t,o,h,l,cl:b.Bar(t,o,h,l,cl,1,.5)
    a,n,h=p(-1,100,0),p(1,110,900),p(-1,98,1800)
    prior=[c(2700,100,105,99,104),c(3600,104,108,103,107)]
    bar=c(4500,107,113,106,112)
    assert local_reversal(1,bar,prior,[a,n,h],1800)["pivot"]==n
    assert reaction_reversal(1,bar,prior,[n,h],1800)["head"]==h
    assert local_reversal(1,c(4500,107,113,106,109),prior,[a,n,h],1800) is None
    assert local_reversal(1,bar,prior+[c(4050,109,112,108,111)],[a,n,h],1800) is None
    assert local_reversal(1,bar,prior,[a,n,h],4000) is None
    assert local_reversal(1,c(4500,107,113,97,112),prior,[a,n,h],1800) is None
    assert local_reversal(1,bar,prior,[p(-1,97,0),n,h],1800) is None
    # Mirror SHORT geometry.
    a,n,h=p(1,110,0),p(-1,100,900),p(1,112,1800)
    prior=[c(2700,110,111,105,106),c(3600,106,107,102,103)]
    bar=c(4500,103,104,97,98)
    assert local_reversal(-1,bar,prior,[a,n,h],1800)["pivot"]==n
    assert reaction_reversal(-1,bar,prior,[n,h],1800)
    assert reaction_reversal(-1,bar,prior,[h,n],1800) is None

if __name__=="__main__":self_test()
