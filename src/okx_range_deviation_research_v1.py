"""Research only: causal Fibonacci-confirmed H4 range and H4/D1/W1 inside-bar deviation."""
from unittest.mock import patch
from src.okx_entry_evidence_gate_v1 import confirmed_pivots, structural_plan, COST_ESTIMATE_BPS
from src.okx_m15_structural_gate import pending_limit_plans, evaluate as original_gate
from src.okx_paper_signal_v1 import evaluate as original_signal

H4=14400
M15=900
DAY=86400
WEEK=604800
MODELS=("FIB_H4","IB_H4","IB_D1","IB_W1")
CACHE={}
def aggregate(bars,step,offset=0):
    groups={}
    for b in bars:
        t=(b["t"]-offset)//step*step+offset
        groups.setdefault(t,[]).append(b)
    result=[]
    for t,group in sorted(groups.items()):
        if [b["t"] for b in group]!=list(range(t,t+step,H4)):continue
        result.append(dict(t=t,o=group[0]["o"],h=max(b["h"] for b in group),l=min(b["l"] for b in group),c=group[-1]["c"]))
    return result

def active(bounds,bars,step):
    return not any(b["t"]+step>bounds["confirmed_at"] and not bounds["low"]<=b["c"]<=bounds["high"] for b in bars)

def inside_bounds(bars,step,kind):
    for a,b in reversed(list(zip(bars,bars[1:]))):
        if b["t"]!=a["t"]+step:continue
        if b["h"]<a["h"] and b["l"]>a["l"]:
            r=dict(kind=kind,low=b["l"],high=b["h"],confirmed_at=b["t"]+step,anchor_open=b["t"],mother_open=a["t"])
            return r if active(r,bars,step) else None
    return None

def fib_bounds(bars):
    """H4 impulse must body-break prior swing; first confirmed opposite pivot;
    midpoint touch and rejection inside the range; confirmation never before both pivots."""
    if len(bars)<12:return None
    at=bars[-1]["t"]+H4
    highs=confirmed_pivots(bars,H4,"long",at)
    lows=confirmed_pivots(bars,H4,"short",at)
    found=[]
    for down,ends,opposite in ((True,lows,highs),(False,highs,lows)):
        for p in ends:
            before=[x for x in opposite if x["pivot_at"]<p["pivot_at"]]
            after=[x for x in opposite if x["pivot_at"]>p["pivot_at"]]
            if not before or not after:continue
            h=before[-1];q=after[0]
            prev=[x for x in ends if x["pivot_at"]<h["pivot_at"]]
            if not prev:continue
            v=prev[-1]["level"]
            if not any((b["c"]<v if down else b["c"]>v) for b in bars if h["pivot_at"]<b["t"]<=p["pivot_at"]):continue
            lo,hi=sorted((p["level"],q["level"]))
            if hi<=lo or (down and not p["level"]<q["level"]) or (not down and not p["level"]>q["level"]):continue
            mid=(lo+hi)/2
            # First opposite swing remains the anchor; no later expansion before midpoint confirmation.
            if any(b["l"]<lo or b["h"]>hi for b in bars if p["pivot_at"]<b["t"]<=q["pivot_at"]):continue
            for b in bars:
                if b["t"]<=q["pivot_at"]:continue
                if b["l"]<lo or b["h"]>hi:break
                reacted=(b["l"]<=mid<b["c"] if down else b["h"]>=mid>b["c"])
                if not reacted:continue
                confirm=max(p["confirmed_at"],q["confirmed_at"],b["t"]+H4)
                if confirm>at:break
                if any(x["l"]<lo or x["h"]>hi for x in bars if b["t"]<x["t"]<confirm):break
                found.append(dict(kind="FIB_H4",low=lo,high=hi,mid=mid,confirmed_at=confirm,
                                  impulse_direction="down" if down else "up",anchor_open=p["pivot_at"],first_opposite_open=q["pivot_at"],reaction_open=b["t"]))
                break
    if not found:return None
    r=max(found,key=lambda r:(r["confirmed_at"],r["anchor_open"]))
    return r if active(r,bars,H4) else None

def major_levels(h4,at):
    """Previous completed UTC day/week extremes, plus confirmed D1/W1 pivots.
    Each level carries its first usable timestamp. Never read an open source bar."""
    out=[]
    for step,offset,prefix in ((DAY,0,"D1"),(WEEK,4*DAY,"W1")):
        bars=[b for b in aggregate(h4,step,offset) if b["t"]+step<=at]
        if not bars:continue
        prev=bars[-1]
        for side,field,suffix in (("high","h","H"),("low","l","L")):
            out.append(dict(level=prev[field],side=side,kind="P"+prefix+suffix,available_at=prev["t"]+step))
        for direction,side in (("long","high"),("short","low")):
            for p in confirmed_pivots(bars,step,direction,at):
                out.append(dict(level=p["level"],side=side,kind=prefix+"_SWING_"+side.upper(),available_at=p["confirmed_at"]))
    return out

def touches(bar,lvl):
    return bar["h"]>=lvl["level"] if lvl["side"]=="high" else bar["l"]<=lvl["level"]

def inside_liquidity(r,h4):
    """Qualify at the inside candle close, not at a later deviation.
    Before: untouched major level outside the IB, distance <= one IB width.
    After: first touch/break during mother or inside candle; wick/body distinguished.
    """
    lo,hi=r["low"],r["high"];width=hi-lo
    if width<=0:return None
    mother=r["mother_open"];anchor=r["anchor_open"];end=r["confirmed_at"]
    observed=[b for b in h4 if b["t"]+H4<=end]
    found=[]
    levels=major_levels(observed,mother)+major_levels(observed,anchor)
    for lvl in levels:
        price=lvl["level"];avail=lvl["available_at"]
        if not observed or avail<observed[0]["t"]:continue
        hits=[b for b in observed if b["t"]>=avail and touches(b,lvl)]
        if hits:
            hit=hits[0]
            if not mother<=hit["t"]<end:continue
            broke=hit["c"]>price if lvl["side"]=="high" else hit["c"]<price
            # A mere equality/touch is not a sweep or break.
            crossed=hit["h"]>price if lvl["side"]=="high" else hit["l"]<price
            if crossed:found.append({**lvl,"relation":"after_break" if broke else "after_sweep","event_open":hit["t"]})
        else:
            dist=price-hi if lvl["side"]=="high" else lo-price
            if 0<dist<=width:found.append({**lvl,"relation":"before","distance":dist})
    if not found:return None
    return min(found,key=lambda v:(v["relation"]=="before",v.get("distance",0),-v.get("event_open",0),v["kind"]))

def qualified_inside_bounds(bars,step,kind,h4):
    for i in range(len(bars)-1,0,-1):
        a,b=bars[i-1:i+1]
        if b["t"]!=a["t"]+step or not (b["h"]<a["h"] and b["l"]>a["l"]):continue
        r=dict(kind=kind,low=b["l"],high=b["h"],confirmed_at=b["t"]+step,anchor_open=b["t"],mother_open=a["t"])
        if not active(r,bars,step):continue
        evidence=inside_liquidity(r,h4)
        if evidence:return {**r,"major_liquidity":evidence}
    return None

def ranges(h4):
    key=(h4[0]["t"],h4[-1]["t"]) if h4 else None
    if key is None:return []
    if key not in CACHE:
        values=[fib_bounds(h4),qualified_inside_bounds(h4,H4,"IB_H4",h4),
                qualified_inside_bounds(aggregate(h4,DAY),DAY,"IB_D1",h4),
                qualified_inside_bounds(aggregate(h4,WEEK,4*DAY),WEEK,"IB_W1",h4)]
        CACHE.clear();CACHE[key]=[x for x in values if x]
    return CACHE[key]

def deviation_events(m15,r,close):
    """Sweep outside a pre-known range, close back inside, then fresh body break.
    Structural reference is a two-right-confirmed internal M15 pivot at sweep open."""
    lo,hi=r["low"],r["high"];out=[]
    recent=m15[-50:]
    for j in range(max(1,len(recent)-2),len(recent)):
        shift=recent[j];sc=shift["t"]+M15
        if not 0<=close-sc<1800 or not lo<=shift["c"]<=hi:continue
        for direction in ("long","short"):
            long=direction=="long"
            for i in range(j-1,max(-1,j-49),-1):
                sweep=recent[i]
                if sweep["t"]<r["confirmed_at"]:break
                extreme=sweep["l"] if long else sweep["h"]
                if not (extreme<lo if long else extreme>hi):continue
                later=recent[i+1:j+1]
                if any((b["l"]<extreme if long else b["h"]>extreme) for b in later):continue
                if any((b["h"]>=hi if long else b["l"]<=lo) for b in recent[i:j+1]):continue
                if not any(lo<=b["c"]<=hi for b in recent[i:j]):continue
                piv=confirmed_pivots(m15,M15,direction,sweep["t"])
                piv=[p for p in piv if lo<p["level"]<hi and p["pivot_at"]>=sweep["t"]-12*3600]
                if not piv:continue
                neck=piv[-1]["level"]
                if not (recent[j-1]["c"]<=neck<shift["c"] if long else recent[j-1]["c"]>=neck>shift["c"]):continue
                if any((b["c"]>neck if long else b["c"]<neck) for b in recent[i:j]):continue
                out.append(dict(direction=direction,head=extreme,head_open=sweep["t"],neckline=neck,shift_close=sc))
                break
    return out

def range_plan(r,frames,direction,entry,head,poi,close,*,separate_fta=True):
    long=direction=="long";lo,hi=r["low"],r["high"]
    if not lo<entry<hi or not (head<lo if long else head>hi):
        return {"status":"withheld","reason":"entry_not_inside_confirmed_range"}
    normal=structural_plan(frames,direction,entry,head,poi,close,separate_fta=True)
    if normal.get("reason") in ("entry_inside_opposing_poi","invalid_geometry","invalid_head"):
        return normal
    cost=COST_ESTIMATE_BPS
    stop=head*(.9997 if long else 1.0003);tp=hi if long else lo
    fee=entry*cost/10000
    rr=(abs(tp-entry)-fee)/(abs(entry-stop)+fee)
    fta=normal.get("fta",tp)
    use_fta=entry<fta<=tp if long else tp<=fta<entry
    return dict(status="paper_candidate" if rr>=2 else "withheld",reason="net_rr_pass" if rr>=2 else "net_rr_below_two",
                entry=entry,stop_loss=stop,take_profit=tp,target_kind="opposite_range_boundary",rr_net_estimate=rr,cost_bps=cost,
                fta=fta if use_fta else tp,fta_kind=normal.get("fta_kind","range_boundary") if use_fta else "range_boundary",
                fta_zone=normal.get("fta_zone") if use_fta else None,management="fta_or_ltf_shift_be_v1",trade_signal=None)

def augmented_gate(snapshot,now=None):
    observed=original_gate(snapshot,now)
    if observed["status"]!="observed":return observed
    frames=snapshot["timeframes"]
    close=frames["5m"]["bars"][-1]["t"]+300
    for r in ranges(frames["4h"]["bars"]):
        for q in deviation_events(frames["15m"]["bars"],r,close):
            with patch("src.okx_m15_structural_gate.structural_plan",side_effect=lambda *a,**kw:range_plan(r,*a,**kw)):
                plans=pending_limit_plans(frames,q,close,"MTF_POI_QM_M15")
            for p in plans:
                p.update(deviation_model=r["kind"],range_evidence=r,deviation_extreme=q["head"],deviation_sweep_open=q["head_open"])
            observed["structural_research"].extend(plans)
    return observed

def signal_gate(confluence,gate,now=None):
    out=original_signal(confluence,gate,now)
    p=out.get("paper_signal")
    if p and p.get("deviation_model"):
        out["paper_signal"]={**p,"model":"RANGE_DEVIATION_"+p["deviation_model"]}
    return out

def attach_admission(original,preview,rows,now,enabled=False):
    row=original(preview,rows,now,enabled)
    p=preview.get("paper_signal") or {}
    if row and p.get("deviation_model"):
        row.update({k:p[k] for k in ("deviation_model","range_evidence","deviation_extreme","deviation_sweep_open")})
    return row
