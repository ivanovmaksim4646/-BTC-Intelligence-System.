"""#19 research: causal context, active barriers, explicit experimental proxies.
Not production trading or a claim that the course specifies numerical thresholds.
"""
import bisect
from functools import lru_cache
from src.okx_entry_evidence_gate_v1 import prior_poi_zones, confirmed_pivots, fvg_test_depth, VENUE
from src.okx_m15_structural_gate import ob_zones
from src.okx_fvg_width_research_v1 import allowed

DAY=86400
STEPS={"15m":900,"1h":3600,"4h":14400,"1d":DAY}
MIN_FTA_R=1.0

def local_shift(bars,step,i,direction):
    """2/2 confirmed pivot before touch open, first subsequent body close.
    2/2 is a research proxy, not a prescribed course definition."""
    if i<5 or i>=len(bars)-1:return None
    long=direction=="long";key="h" if long else "l"
    touch=bars[i];level_list=[]
    for k in range(2,i-2):
        v=bars[k][key]
        if all((v>bars[j][key] if long else v<bars[j][key]) for j in range(k-2,k+3) if j!=k):
            level_list.append((k,v))
    if not level_list:return None
    k,level=level_list[-1]
    beyond=lambda b:b["c"]>level if long else b["c"]<level
    if any(beyond(b) for b in bars[k+1:i+1]):return None
    extreme=touch["l" if long else "h"]
    for b in bars[i+1:]:
        if (b["l"]<extreme if long else b["h"]>extreme):return None
        if beyond(b):
            return dict(direction=direction,touch_at=touch["t"],swing_at=bars[k]["t"],
                swing_level=level,extreme=extreme,shift_close=b["t"]+step,
                shift_price=b["c"],pivot_rule="two_left_right_research")
    return None

def overlap(b,z):return b["l"]<=z["high"] and b["h"]>=z["low"]

def breached(b,z):
    return b["c"]<z["low"] if z["direction"]=="long" else b["c"]>z["high"]

def traversed(b,z):
    return b["l"]<=z["low"] if z["direction"]=="long" else b["h"]>=z["high"]

def active(z,bars,step,at,full=True):
    later=(b for b in bars if b["t"]>=z["available_at"] and b["t"]+step<=at)
    return not any(breached(b,z) or (full and z["kind"] in ("FVG","IFVG") and traversed(b,z)) for b in later)

def qualified_ob(z,bars,step):
    """A same-TF OB must have a causal liquidity sweep or existing POI test
    near its formation. Three-bar formation leg and 2/2 pivots are proxies.
    LTF entry OB already has independent MTF touch + confirmed Shift."""
    long=z["direction"]=="long"
    k=next((i for i,b in enumerate(bars) if b["t"]==z["formed"]),None)
    if k is None or k<5:return None
    for i in range(max(4,k-2),k+1):
        b=bars[i]
        piv=confirmed_pivots(bars[:i],step,"short" if long else "long",b["t"])
        for p in reversed(piv):
            v=p["level"]
            earlier=[x for x in bars[:i] if x["t"]>p["pivot_at"]]
            if any((x["l"]<=v if long else x["h"]>=v) for x in earlier):continue
            if (b["l"]<v<b["c"] if long else b["h"]>v>b["c"]):
                return {"kind":"liquidity_sweep","level":v,"at":b["t"]}
        for q in prior_poi_zones(bars[:i],step,b["t"],z["direction"]):
            if active(q,bars[:i],step,b["t"]) and overlap(b,q) and not breached(b,q) and not traversed(b,q):
                return {"kind":"prior_imbalance_test","poi":q,"at":b["t"]}
    return None

def barriers(frames,direction,at):
    """Subordinate/MTF FTA and D1 obstacles, never label D1 as LTF FTA.
    Include IFVG as user-specific extension. Full traversal freshness proxy."""
    opp="short" if direction=="long" else "long"
    out=[]
    for tf,step in STEPS.items():
        bars=frames.get(tf,{}).get("bars",[])
        if not bars:continue
        for z in prior_poi_zones(bars,step,at,opp)+ob_zones(bars,step,at,opp):
            if not active(z,bars,step,at):continue
            # A lower-timeframe closed candle can invalidate a senior barrier.
            if any(not active(z,frames.get(t,{}).get("bars",[]),s,at)
                   for t,s in STEPS.items() if s<step):continue
            out.append({**z,"tf":tf,"active":True})
    return out

def nearest(zones,direction,entry,at,tf=None):
    long=direction=="long";out=[]
    for z in zones:
        if z.get("direction")==direction or z.get("active") is not True or z["available_at"]>at:continue
        if tf is not None and z.get("tf")!=tf:continue
        lo,hi=z["low"],z["high"]
        if lo<=entry<=hi:dist=0.0
        elif long and lo>entry:dist=lo-entry
        elif not long and hi<entry:dist=entry-hi
        else:continue
        out.append({**z,"distance":dist,"entry_inside":dist==0})
    return min(out,key=lambda z:(z["distance"],-STEPS[z["tf"]])) if out else None

def barrier_gate(zones,direction,entry,stop,target,at,min_r=MIN_FTA_R):
    """Research threshold: wait until barrier is no longer active or distance
    is at least 1 gross R. Only obstacles on the path to final TP count."""
    risk=abs(entry-stop)
    if risk<=0:return False,None
    z=nearest(zones,direction,entry,at)
    if not z or z["distance"]>abs(target-entry):return True,z
    return (not z["entry_inside"] and z["distance"]/risk>=min_r),z

def daily_bars(h4):
    out=[]
    for i in range(0,len(h4)-5):
        seq=h4[i:i+6];t=seq[0]["t"]
        if t%DAY or any(b["t"]!=t+j*14400 for j,b in enumerate(seq)):continue
        out.append(dict(t=t,o=seq[0]["o"],h=max(b["h"] for b in seq),l=min(b["l"] for b in seq),c=seq[-1]["c"]))
    return out

def daily_context(frames,z,touch_at,direction):
    """Strict three-period experimental route: closed D1 POI or D1 liquidity,
    H4 reaction/Shift, then H4 origin formed in that reaction and M15 Shift.
    Only closed evidence. 18 H4 bars is explicit research lookback."""
    if z["tf"]!="4h":return None
    h4=[b for b in frames["4h"]["bars"] if b["t"]+14400<=touch_at]
    d1=frames.get("1d",{}).get("bars",[])
    long=direction=="long"
    for i in range(len(h4)-2,max(4,len(h4)-19),-1):
        b=h4[i]
        if b["t"]>z["formed"]:continue
        q=local_shift(h4,14400,i,direction)
        if not q or q["shift_close"]>touch_at:continue
        if any((x["l"]<q["extreme"] if long else x["h"]>q["extreme"]) for x in h4[i+1:]):continue
        prior=[x for x in d1 if x["t"]+DAY<=b["t"]]
        if not prior:continue
        for p in prior_poi_zones(prior,DAY,b["t"],direction)+ob_zones(prior,DAY,b["t"],direction):
            if p["kind"]=="OB" and not qualified_ob(p,prior,DAY):continue
            if not active(p,prior,DAY,b["t"]) or not active(p,h4[:i],14400,b["t"]):continue
            if overlap(b,p) and not breached(b,p) and (p["kind"]=="OB" or not traversed(b,p)) and not any(breached(x,p) for x in h4[i+1:]):
                return {"kind":"D1_POI","poi":p,"h4_shift":q}
        side="short" if long else "long"
        levels=[(p["level"],p["pivot_at"]+DAY,"D1_swing") for p in confirmed_pivots(prior,DAY,side,b["t"])]
        levels.append((prior[-1]["l" if long else "h"],prior[-1]["t"]+DAY,"PDL" if long else "PDH"))
        for level,since,kind in levels:
            if since<h4[0]["t"]:continue
            if any((x["l"]<=level if long else x["h"]>=level) for x in h4[:i] if x["t"]>=since):continue
            if (b["l"]<level<b["c"] if long else b["h"]>level>b["c"]):
                return {"kind":kind,"level":level,"h4_shift":q}
    return None

def evaluate(snapshot,now,strict=False):
    from src.okx_market_context_v1 import validate_frame
    from src.okx_entry_evidence_gate_v1 import fresh
    out={"candidates":[],"rejections":[]}
    if snapshot.get("source")!=VENUE or snapshot.get("status")!="verified" or not fresh(snapshot.get("collected_at_utc"),now):
        out["rejections"].append("unverified_snapshot");return out
    frames=snapshot["timeframes"]
    for tf,step in (("5m",300),("15m",900),("1h",3600),("4h",14400)):
        if validate_frame(frames.get(tf),step,now) is None:
            out["rejections"].append("invalid_"+tf);return out
    bars=frames["15m"]["bars"];close=bars[-1]["t"]+900
    if not 0<=now.timestamp()-close<900:return out
    cached_barriers={}
    for i in range(max(5,len(bars)-13),len(bars)-1):
        touch=bars[i]
        for direction in ("long","short"):
            q=local_shift(bars,900,i,direction)
            if not q or q["shift_close"]!=close:continue
            for tf,step in (("1h",3600),("4h",14400)):
                if strict and tf!="4h":continue
                ht=frames[tf]["bars"]
                for z in prior_poi_zones(ht,step,touch["t"],direction)+ob_zones(ht,step,touch["t"],direction):
                    if not overlap(touch,z) or not allowed(z,step):continue
                    if not active(z,ht,step,close) or not active(z,bars,900,close):
                        out["rejections"].append("origin_invalidated_or_traversed");continue
                    depth=None;ob_evidence=None
                    if z["kind"] in ("FVG","IFVG"):
                        depth=fvg_test_depth(frames,tf,z,touch["t"]+900,touch["t"],close)
                        if not depth["valid"]:
                            out["rejections"].append(z["kind"]+"_"+depth["reason"]);continue
                    else:
                        ob_evidence=qualified_ob(z,ht,step)
                        if not ob_evidence:
                            out["rejections"].append("origin_ob_no_prior_factor");continue
                    origin={**z,"tf":tf,"role":"context_not_entry","depth":depth,"ob_evidence":ob_evidence}
                    ctx=daily_context(frames,origin,touch["t"],direction) if strict else None
                    if strict and not ctx:
                        out["rejections"].append("missing_D1_H4_reaction_chain");continue
                    if direction not in cached_barriers:cached_barriers[direction]=barriers(frames,direction,close)
                    fta=nearest(cached_barriers[direction],direction,q["shift_price"],close,"15m")
                    out["candidates"].append({**q,"model":"TDA19","working_poi":origin,
                        "entry_model":"shift_close_reference_not_fill","fta":fta,"daily_context":ctx,
                        "status":"withheld" if fta and fta["entry_inside"] else "research_observed"})
    return out
