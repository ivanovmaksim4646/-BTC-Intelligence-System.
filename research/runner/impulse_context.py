"""Research only: event-time impulse snapshots and M15 zone lineage."""
from collections import deque
from research.baseline import replay as b
from research.runner.fibonacci_context import depth, LEVELS, TF_NAMES

MODES=("control","impulse","journal")

class Impulse:
    def __init__(self,tf):
        self.tf=tf
        self.bars=deque(maxlen=512)
        self.states=deque(maxlen=512)
        self.leg=None

    def close(self,bar,now,event,pivot):
        self.bars.append(bar)
        p=self.leg
        if event and event["kind"]=="unprotected_break":
            p=None
        elif event and event["kind"] in ("initial_break","continuation_bos","reversal_shift"):
            d=event["direction"];anchor=event["protected"]
            if p is None or p["d"]!=d or p["origin_t"]!=anchor.t:
                segment=[x for x in self.bars if anchor.t<=x.t<=bar.t]
                if (segment and segment[0].t==anchor.t and len(segment)>1 and
                    not any(d*((x.l if d==1 else x.h)-anchor.px)<0 for x in segment[1:])):
                    tip=max(segment[1:],key=lambda x:d*(x.h if d==1 else x.l))
                    value=tip.h if d==1 else tip.l
                    if d*(value-anchor.px)>0:
                        p=dict(d=d,origin=anchor.px,origin_t=anchor.t,extreme=value,extreme_t=tip.t,
                               known_at=now,break_level=event["pivot"].px,break_at=now,
                               phase="impulse",correction_at=None,correction_reason=None,
                               deepest=0.,sweep_at=None)
                    else:p=None
                else:p=None
        if p:
            d=p["d"];adverse=bar.l if d==1 else bar.h;tip=bar.h if d==1 else bar.l
            if d*(adverse-p["origin"])<0:
                p=None
            else:
                if p["phase"]=="correction":
                    if d*(bar.c-p["extreme"])>0:
                        p.update(phase="impulse",extreme=tip,extreme_t=bar.t,
                                 correction_at=None,correction_reason=None,deepest=0.,sweep_at=None)
                    elif d*(tip-p["extreme"])>0:
                        p["sweep_at"]=now
                elif d*(tip-p["extreme"])>0:
                    p.update(extreme=tip,extreme_t=bar.t)
                if p["phase"]=="impulse":
                    # The end of an impulse is defined by a causally confirmed
                    # price swing. No Fibonacci ratio can define an impulse,
                    # its direction, or when it ends.
                    confirmed_tip=(pivot is not None and pivot.side==d and
                                   pivot.t==p["extreme_t"] and pivot.px==p["extreme"])
                    if confirmed_tip:
                        p.update(phase="correction",correction_at=now,
                                 correction_reason="confirmed_tip")
                if p["phase"]=="correction":
                    v=depth(d,p["origin"],p["extreme"],adverse)
                    if v is not None:p["deepest"]=max(p["deepest"],v)
        self.leg=p
        # Copy scalar state; subsequent bars cannot rewrite an old decision.
        self.states.append((now,dict(p) if p else None))

    def at(self,t):
        return next((dict(p) if p else None for close,p in reversed(self.states) if close<=t),None)

def view(p,d,entry,head,as_of):
    if not p:return {"available":False,"as_of":as_of,"reason":"no_confirmed_impulse"}
    if p["phase"]!="correction":return {"available":False,"as_of":as_of,"reason":"impulse_not_completed","structure":dict(p)}
    en=depth(p["d"],p["origin"],p["extreme"],entry)
    hd=depth(p["d"],p["origin"],p["extreme"],head)
    levels={str(v):p["extreme"]+(p["origin"]-p["extreme"])*v for v in LEVELS}
    return {**p,"available":True,"as_of":as_of,"aligned":p["d"]==d,
            "entry_depth":en,"head_depth":hd,"head_in_ote":.618<=hd<=.786,
            "levels":levels}

def context(legs,idea,now):
    h=idea["local_head"];d=idea["d"];entry=idea["entry_limit"]
    return {TF_NAMES[tf]:{"before_head":view(leg.at(h["t"]),d,entry,h["px"],h["t"]),
                          "at_shift":view(leg.at(now),d,entry,h["px"],now)}
            for tf,leg in legs.items()}

def linked_zone(d,head,bar,prior,zones,filled,first_tests,now,allowed,tf=900):
    """Choose closest still-fresh zone in the head-to-neckline impulse.
    Zone source timestamps must be >= head. Inversion uses its confirmation
    bar, not a fictional new original FVG. No target/RR input.
    """
    sequence={x.t:x for x in prior+[bar] if x.t>=head.t}
    tip=max(d*(x.h if d==1 else x.l) for x in sequence.values())
    found=[]
    for q in zones:
        if q.side!=d or q.kind not in allowed or q in filled or (tf,q) in first_tests:continue
        if not head.t<q.born<=now:continue
        span={"FVG":3*tf,"OB":2*tf,"IFVG":tf,"Rejection":tf}.get(q.kind)
        if span is None or q.born-span<head.t:continue
        source=[sequence.get(t) for t in range(q.born-span,q.born,tf)]
        if any(x is None for x in source):continue
        confirm=source[-1]
        entry=q.hi if d==1 else q.lo
        if d*(bar.c-entry)<=0:continue
        if min(d*q.lo,d*q.hi)<d*head.px or max(d*q.lo,d*q.hi)>tip:continue
        if q.kind=="FVG":
            if d*(source[1].c-source[1].o)<=0:continue
        elif q.kind=="OB":
            if d*(source[0].c-source[0].o)>=0 or d*(confirm.c-confirm.o)<=0:continue
        elif d*(confirm.c-confirm.o)<=0:continue
        found.append((abs(bar.c-entry),-q.born,q.kind,q,{"source_from":source[0].t,"source_to":confirm.t+tf,
                    "head_t":head.t,"shift_at":now,"entry":entry,"zone_kind":q.kind}))
    if not found:return None
    _,_,_,q,trace=min(found,key=lambda v:v[:3])
    return q,trace

def self_test():
    for d in (1,-1):
        cv=lambda x: x if d==1 else 300-x
        def c(t,o,h,l,cl):
            return b.Bar(t,cv(o),max(cv(h),cv(l)),min(cv(h),cv(l)),cv(cl),1,.5)
        def z(kind,lo,hi,born):return b.Zone(kind,d,min(cv(lo),cv(hi)),max(cv(lo),cv(hi)),born)
        leg=Impulse(900)
        p=b.Pivot(-d,cv(100),0);neck=b.Pivot(d,cv(120),-900)
        leg.close(c(0,105,110,100,107),900,None,None)
        leg.close(c(900,107,130,106,129),1800,{"kind":"initial_break","direction":d,"protected":p,"pivot":neck},None)
        assert not view(leg.at(1800),d,cv(120),cv(117),1800)["available"]
        leg.close(c(1800,129,128+1,115,117),2700,None,None)
        assert leg.at(2700)["phase"]=="impulse"
        assert not view(leg.at(2700),d,cv(120),cv(117),2700)["available"]
        leg.close(c(2700,117,125,110,115),3600,None,b.Pivot(d,cv(130),900))
        old=leg.at(3600);assert old["phase"]=="correction"
        assert view(old,d,cv(112),cv(109),3600)["head_in_ote"]
        leg.close(c(3600,115,131,110,115),4500,None,None)
        assert leg.at(4500)["extreme"]==cv(130) and leg.at(4500)["sweep_at"]==4500
        assert leg.at(3600)==old
        leg.close(c(4500,115,135,114,134),5400,None,None)
        assert leg.at(5400)["phase"]=="impulse"
        assert not view(leg.at(5400),d,cv(120),cv(117),5400)["available"]
        leg.close(c(5400,134,135,99,110),6300,None,None)
        assert leg.at(6300) is None and leg.at(3600)==old
        head=b.Pivot(-d,cv(100),0)
        prior=[c(0,105,110,100,109),c(900,109,120,108,119)]
        bar=c(1800,119,130,118,129)
        gap=z("FVG",110,118,2700)
        older=z("OB",104,106,900)
        assert linked_zone(d,head,bar,prior,[older,gap],set(),{},2700,{"FVG","OB"})[0]==gap
        assert linked_zone(d,head,bar,prior,[older,gap],set(),{(900,gap):2700},2700,{"FVG","OB"}) is None
        assert linked_zone(d,head,bar,prior,[older],set(),{},2700,{"FVG","OB"}) is None
if __name__=="__main__":self_test()
