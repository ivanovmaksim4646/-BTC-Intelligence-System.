"""Research-only causal protected-swing structure.

A break of an internal pivot never flips the established directional
structure. Confirmation and execution consume closed candles only.
This is a fixed structural hypothesis, not a discretionary chart label.
"""
from research.baseline import replay as b

class ProtectedStructure:
    def __init__(self):
        self.trend=0
        self.protected=None
        self.external=None
        self.shift_time=None
        self.shift_pivot=None
        self.shift_close=None
        self.last_seen={}
        self.last_break={}
        self.latest=None

    def close(self,bar,now,last):
        """last contains causally confirmed pivots available at this close."""
        self.latest=None
        for side,p in last.items():
            self.last_seen[side]=p
        # A reversal must break the protected opposite swing, not merely
        # the latest fractal. A recross never generates another reversal.
        if self.trend and self.protected is not None:
            d=-self.trend;p=self.protected
            if d*(bar.c-p.px)>0:
                q=self.last_seen.get(-d)
                if q is None or q.t<=p.t or self.last_break.get(-d)==q.t:
                    # No valid new protecting swing yet; do not infer one.
                    self.latest={"kind":"unprotected_break","direction":d,"pivot":p,"close":now}
                    self.trend=0;self.protected=None;self.external=None
                    self.shift_time=None;self.shift_pivot=None;self.shift_close=None
                    return self.latest
                old=self.trend
                self.trend=d;self.protected=q;self.external=p
                self.last_break[d]=p.t
                self.shift_time=now;self.shift_pivot=p;self.shift_close=bar.c
                self.latest={"kind":"reversal_shift","direction":d,"pivot":p,"protected":q,"previous_trend":old,"close":now}
                return self.latest
        for d in (1,-1):
            p=self.last_seen.get(d)
            if p is None or d*(bar.c-p.px)<=0 or self.last_break.get(d)==p.t:continue
            self.last_break[d]=p.t
            q=self.last_seen.get(-d)
            if self.trend==0:
                if q is None or q.t>=now or self.last_break.get(-d)==q.t:continue
                self.trend=d;self.protected=q;self.external=p
                self.latest={"kind":"initial_break","direction":d,"pivot":p,"protected":q,"close":now}
                return self.latest
            if d==self.trend and self.external is not None and d*(p.px-self.external.px)>0:
                # The pullback must be later than the previous broken
                # external swing and improve (never loosen) protection.
                if q is not None and self.external.t<q.t<now and self.last_break.get(-d)!=q.t and d*(q.px-self.protected.px)>0:
                    self.protected=q
                self.external=p
                self.latest={"kind":"continuation_bos","direction":d,"pivot":p,"protected":self.protected,"close":now}
                return self.latest
            self.latest={"kind":"internal_break","direction":d,"pivot":p,"protected":self.protected,"close":now}
            return self.latest
        return None

def self_test():
    p=b.Pivot; s=ProtectedStructure()
    def candle(t,c):return b.Bar(t,c,c+.5,c-.5,c,1,.5)
    def event(t,c,hi,lo):return s.close(candle(t,c),t+900,{1:hi,-1:lo})
    h=p(1,110,0);l=p(-1,100,900)
    e=event(3600,111,h,l)
    assert e["kind"]=="initial_break" and s.protected==l
    # A pullback's internal low is NOT the protected low.
    h2=p(1,115,4500);l2=p(-1,107,5400)
    e=event(8100,106,h2,l2)
    assert e["kind"]=="internal_break" and s.trend==1 and s.protected==l
    # Fresh external continuation promotes the higher protecting low.
    l2=p(-1,105,8100)
    e=event(11700,116,h2,l2)
    assert e["kind"]=="continuation_bos" and s.protected==l2
    # Wick below protected level with close above cannot shift.
    e=s.close(b.Bar(12600,110,111,104,108,1,.5),13500,{1:h2,-1:l2})
    assert s.trend==1 and (e is None or e["kind"]!="reversal_shift")
    # Later confirmed swing supports the new reversed structure.
    h3=p(1,118,13500);l3=p(-1,109,14400)
    e=event(18000,104,h3,l3)
    assert e["kind"]=="reversal_shift" and s.trend==-1 and s.protected==h3 and s.shift_pivot==l2
    e=event(18900,103,h3,l3)
    assert e is None or e["kind"]!="reversal_shift"
    # Mirror symmetry for SHORT continuation and reversal.
    s=ProtectedStructure()
    e=event(3600,99,p(1,110,900),p(-1,100,0))
    assert e["kind"]=="initial_break" and s.trend==-1
    e=event(8100,104,p(1,103,5400),p(-1,95,4500))
    assert e["kind"]=="internal_break" and s.trend==-1
    e=event(11700,94,p(1,105,8100),p(-1,95,4500))
    assert e["kind"]=="continuation_bos" and s.protected.px==105
    e=event(18000,106,p(1,101,14400),p(-1,90,13500))
    assert e["kind"]=="reversal_shift" and s.trend==1

if __name__=="__main__":
    self_test()
    print("Protected structure regression checks passed")
