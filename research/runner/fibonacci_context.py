"""Causal multi-timeframe Fibonacci context, fixed research definitions.
Use a protected structural impulse, never anchor on a future pivot.
A level is a location, not a standalone entry or reversal signal.
"""
from research.baseline import replay as b
from collections import deque
LEVELS=(0,.236,.382,.5,.618,.705,.786,1)
TF_NAMES={900:"M15",3600:"H1",14400:"H4",86400:"D1"}
MODES=("control","pd","ote")

def depth(d,origin,extreme,price):
    span=d*(extreme-origin)
    return d*(extreme-price)/span if span>0 else None

class FibLeg:
    def __init__(self):
        self.leg=None
        self.history=deque(maxlen=512)
    def close(self,bar,now,event):
        self.history.append((bar,now))
        old=self.leg
        if event and event['kind']=='unprotected_break':
            self.leg=None;return
        # A confirmed break of structure defines an impulse in its direction.
        # Its protecting swing must already have been confirmed.
        if event and event["kind"] in ("initial_break","continuation_bos","reversal_shift"):
            d=event["direction"];p=event["protected"]
            if old is None or old["d"]!=d or old["origin_t"]!=p.t:
                segment=[(x,t) for x,t in self.history if p.t<=x.t<=bar.t]
                if not segment or segment[0][0].t!=p.t or p.t>=bar.t:
                    self.leg=None;return
                tipbar,tipclose=max(segment[1:],key=lambda v:d*(v[0].h if d==1 else v[0].l))
                extreme=tipbar.h if d==1 else tipbar.l
                if d*(extreme-p.px)<=0 or any(d*((x.l if d==1 else x.h)-p.px)<0 for x,_ in segment[1:]):
                    self.leg=None;return
                self.leg=dict(d=d,origin=p.px,origin_t=p.t,extreme=extreme,extreme_t=tipbar.t,
                              extreme_confirmed_at=tipclose,confirmed_at=now,phase="impulse",correction_at=None,deepest=0.)
                return
        if not old:return
        d=old["d"]
        # Crossing the origin voids this particular leg, not the entire market.
        if d*((bar.l if d==1 else bar.h)-old["origin"])<0:
            self.leg=None;return
        tip=bar.h if d==1 else bar.l
        # While an impulse extends, wait for a closed pullback >=23.6%.
        # A wick beyond a frozen extreme is recorded, not silently re-anchored.
        if old["phase"]=="impulse":
            if d*(tip-old["extreme"])>0:
                old.update(extreme=tip,extreme_t=bar.t,extreme_confirmed_at=now)
            close_depth=depth(d,old["origin"],old["extreme"],bar.c)
            if close_depth is not None and close_depth>=.236:
                old.update(phase="correction",correction_at=now)
        elif d*(bar.c-old["extreme"])>0:
            # Closed extension resumes the leg; no retrospective swing selection.
            old.update(extreme=tip,extreme_t=bar.t,extreme_confirmed_at=now,phase="impulse",correction_at=None,deepest=0.)
        wick=bar.l if d==1 else bar.h
        value=depth(d,old["origin"],old["extreme"],wick)
        if old["phase"]=="correction" and value is not None:
            old["deepest"]=max(old["deepest"],value)
    def snapshot(self,d,price,head_price,head_t,now,poi=None):
        p=self.leg
        if p is None:return {"available":False,"reason":"no_confirmed_impulse"}
        # A range established after the reaction head is not evidence that
        # the reaction occurred within its retracement. Record but don't pass.
        aligned=p["d"]==d
        en=depth(p["d"],p["origin"],p["extreme"],price)
        hd=depth(p["d"],p["origin"],p["extreme"],head_price)
        levels={str(v):p["extreme"]+(p["origin"]-p["extreme"])*v for v in LEVELS}
        ote_low=min(levels["0.618"],levels["0.786"]);ote_high=max(levels["0.618"],levels["0.786"])
        chronological=p["confirmed_at"]<=head_t and p["extreme_confirmed_at"]<=head_t
        # Snapshot is of an available range, not a guarantee of correction end.
        return {**p,"available":True,"as_of":now,"direction_aligned":aligned,"entry_depth":en,"head_depth":hd,
                "chronological":chronological,"levels":levels,"ote":[ote_low,ote_high],
                "poi_overlaps_ote":bool(poi and poi.lo<=ote_high and poi.hi>=ote_low),
                "entry_pd":bool(aligned and chronological and en is not None and .5<=en<=1),
                "head_pd":bool(aligned and chronological and hd is not None and .5<=hd<=1),
                "head_ote":bool(aligned and chronological and hd is not None and .618<=hd<=.786)}

def context(legs,idea,now):
    d=idea["d"];entry=idea["entry_limit"];h=idea.get("local_head")
    head=h["px"] if h else idea["anchor"];head_t=h["t"] if h else now
    parent=idea["poi_tf"]
    views={TF_NAMES[k]:leg.snapshot(d,entry,head,head_t,now,idea.get("zone") if k==parent else None)
           for k,leg in legs.items()}
    selected=views.get(TF_NAMES.get(parent),{"available":False})
    return {"frames":views,"parent_tf":TF_NAMES.get(parent),"pd_pass":bool(selected.get("entry_pd") and selected.get("head_pd")),
            "ote_pass":bool(selected.get("entry_pd") and selected.get("head_ote") and selected.get("poi_overlaps_ote")),
            "policy":"parent_POI_frame; no timeframe shopping; M15 entry still requires structure"}

def allows(mode,ctx):
    if mode=="control":return True
    if mode=="pd":return ctx["pd_pass"]
    if mode=="ote":return ctx["ote_pass"]
    raise ValueError(mode)

def self_test():
    assert depth(1,100,200,138.2)==.618 or abs(depth(1,100,200,138.2)-.618)<1e-12
    assert abs(depth(-1,200,100,161.8)-.618)<1e-12
    for d,origin,tip,head in [(1,100,200,130),(-1,200,100,170)]:
        leg=FibLeg();p=b.Pivot(-d,origin,0)
        leg.close(b.Bar(0,150,160 if d==1 else origin,origin if d==1 else 140,150,1,.5),3600,None)
        bar=b.Bar(3600,150,tip if d==1 else 160,140 if d==1 else tip,190 if d==1 else 110,1,.5)
        leg.close(bar,7200,{"kind":"continuation_bos","direction":d,"protected":p})
        v=leg.snapshot(d,head,head,10800,14400,b.Zone("OB",d,head-1,head+1,7200))
        assert v["head_ote"] and v["entry_pd"] and v["poi_overlaps_ote"]
        assert not leg.snapshot(-d,head,head,10800,14400)["head_ote"]
        assert not leg.snapshot(d,head,head,3600,14400)["head_ote"]
        # Wick through origin invalidates the range.
        bad=b.Bar(14400,150,201 if d==-1 else 160,99 if d==1 else 140,150,1,.5)
        leg.close(bad,18000,None);assert leg.leg is None
    assert allows("control",{"pd_pass":False,"ote_pass":False})
    assert not allows("ote",{"pd_pass":True,"ote_pass":False})
if __name__=="__main__":self_test()
