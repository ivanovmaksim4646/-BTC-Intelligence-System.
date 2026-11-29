"""Journal-inspired research hypotheses, not a fitted model or live signal gate.
No journal contents or personal trade records are published here.
Only closed candles and already confirmed pivots may inform a decision.
"""
from datetime import datetime, timezone, timedelta
from research.baseline import replay as b
from research.runner.protected_structure import ProtectedStructure

class CalendarStructure:
    """Full UTC calendar periods only; incomplete warmup periods are ignored."""
    def __init__(self, kind):
        self.kind=kind
        self.frame=b.Frame(86400)
        self.structure=ProtectedStructure()
        self.current=None
        self.complete=False
        self.last_close=None
    def bounds(self,t):
        u=datetime.fromtimestamp(t,timezone.utc)
        day=u.replace(hour=0,minute=0,second=0,microsecond=0)
        if self.kind=="W1":
            start=day-timedelta(days=day.weekday())
            end=start+timedelta(days=7)
        else:
            start=day.replace(day=1)
            end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
        return int(start.timestamp()),int(end.timestamp())
    def feed_day(self,bar):
        start,end=self.bounds(bar.t)
        a=self.current
        if a is None or a.t!=start:
            self.complete=bar.t==start
            a=bar._replace(t=start)
        else:
            a=b.Bar(start,a.o,max(a.h,bar.h),min(a.l,bar.l),bar.c,a.v+bar.v,a.buy+bar.buy)
        self.current=a
        if bar.t+86400==end:
            if self.complete:
                p,_,_=self.frame.close(a,end)
                self.structure.close(a,end,self.frame.last)
                self.last_close=end
            self.current=None
    def snapshot(self):
        st=self.structure
        return dict(trend=st.trend or None,closed_at=self.last_close,
                    protected=st.protected._asdict() if st.protected else None,
                    external=st.external._asdict() if st.external else None,
                    zone_count=len(self.frame.zones))

def context(idea,frames,structures,impulses,calendar,levels,now):
    d=idea["d"];entry=idea["entry_limit"];anchor=idea["anchor"]
    risk=abs(entry-anchor)
    # Proxy: clustered confirmed swing liquidity immediately beyond the
    # structural stop. Research threshold, not a user-defined rule.
    # Do not move SL or search a different TP to manufacture RR.
    tf=idea.get("entry_tf",900)
    ps=[p for p in frames[tf].pivots if p.side==-d and p.t<now
        and risk>0 and 0<=d*(anchor-p.px)<=.5*risk]
    compression=len(ps)>=3 and max(p.px for p in ps)-min(p.px for p in ps)<=.25*risk
    states={}
    for k in (3600,14400,86400):
        s=structures[k]; leg=impulses[k].at(now)
        states[str(k)]=dict(trend=s.trend or None,
             phase=leg["phase"] if leg else "unknown",
             aligned=s.trend==d if s.trend else None)
    # Relative internal/external context, not a universal label by TF.
    # Protected/external swings bound the current H4 structural range.
    st=structures[14400];scope=None
    if st.protected and st.external:
        lo,hi=sorted((st.protected.px,st.external.px))
        scope={"low":lo,"high":hi,"entry_inside":lo<=entry<=hi,
               "head_inside":lo<=idea["local_head"]["px"]<=hi}
    return dict(frames=states,calendar={k:v.snapshot() for k,v in calendar.items()},
                h4_range=scope,compression_proxy=compression,
                stop_side_pivots=[p._asdict() for p in ps],
                compression_thresholds={"minimum_pivots":3,"distance_r":.5,"cluster_span_r":.25},
                policy="research hypothesis, no outcome-based input")

def priority(v):
    # Higher timeframe first, then latest contact. No RR or outcomes.
    return (v[1],v[0])

def self_test():
    from types import SimpleNamespace
    from collections import deque
    assert priority((1,14400,None,0))>priority((999,3600,None,0))
    for d in (1,-1):
        cv=lambda x:x if d==1 else 300-x
        idea=dict(d=d,entry_limit=cv(110),anchor=cv(100),local_head={"px":cv(100)})
        pivots=[b.Pivot(-d,cv(p),t) for p,t in [(99,0),(98,900),(99.5,1800)]]
        frames={900:SimpleNamespace(pivots=pivots)}
        structures={k:ProtectedStructure() for k in (3600,14400,86400)}
        impulses={k:SimpleNamespace(at=lambda now:None) for k in structures}
        result=context(idea,frames,structures,impulses,{},None,3600)
        assert result["compression_proxy"]
        frames[900].pivots=pivots[:2]
        assert not context(idea,frames,structures,impulses,{},None,3600)["compression_proxy"]
    week=CalendarStructure("W1")
    mon=int(datetime(2026,1,5,tzinfo=timezone.utc).timestamp())
    for i in range(1,7):
        week.feed_day(b.Bar(mon+i*86400,100,110,90,105,1,.5))
    assert week.last_close is None
    for i in range(7,14):
        week.feed_day(b.Bar(mon+i*86400,100,110,90,105,1,.5))
    assert week.last_close==mon+14*86400 and week.snapshot()["trend"] is None
    month=CalendarStructure("M1")
    assert month.bounds(mon)[1]==int(datetime(2026,2,1,tzinfo=timezone.utc).timestamp())

if __name__=="__main__":self_test()
