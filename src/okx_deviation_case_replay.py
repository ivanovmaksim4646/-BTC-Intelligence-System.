"""Short historical recognition audit; no PnL simulation or live writes.
OKX is a proxy for chart venue, not exact cross-exchange parity.
Expected labels are evaluated only after recognition; no labels as inputs.
"""
import bisect
import datetime as dt
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from src.okx_live_parity_replay_v1 import validate_history
from src.okx_tda23_range_evidence import closed, confirmed_pivots
from src.okx_deviation_episode_research import episodes

ROOT = Path("research/deviation-validation/results")
S=900
DAY=86400
CASES=(
    dict(name="BTC-2025-01-13", symbol="BTC-USDT-SWAP", start="2025-01-12",
         end="2025-01-15", reference=dict(direction="long",low=90900,high=104600,
         extreme=89019.8,entry=91799.9,shift_tf="15m")),
    dict(name="WLD-2026-10-21", symbol="WLD-USDT-SWAP", start="2026-10-20",
         end="2026-10-23", reference=dict(direction="short",low=.466,high=.589,
         extreme=.5982,entry=.5793,shift_tf="1h")),
    # Dates select historical windows only. These holdout labels are sparse;
    # no reference prices, outcomes or admission labels are passed to recognize.
    dict(name="HYPE-2026-09-13", symbol="HYPE-USDT-SWAP", start="2026-09-12",
         end="2026-09-15", reference=dict(direction="long",shift_tf="15m",
         range_tf="4h",context="journal H4 RB and M15 FVG; geometry unannotated")),
    dict(name="FIL-2026-10-19", symbol="FIL-USDT-SWAP", start="2026-10-18",
         end="2026-10-21", reference=dict(direction="long",shift_tf="15m",
         context="journal D1 FTA not considered; geometry unannotated")),
    dict(name="ETH-2026-09-17", symbol="ETH-USDT-SWAP", start="2026-09-16",
         end="2026-09-19", reference=dict(direction="short",range_tf="4h",
         context="journal off-plan; no validated entry or Shift label")),

)

def ts(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def fetch(symbol, lower, end):
    cursor=end; result=[]
    while cursor>lower:
        query=urlencode(dict(instId=symbol,bar="15m",limit=300,after=cursor*1000))
        url="https://www.okx.com/api/v5/market/history-candles?"+query
        for attempt in range(4):
            try:
                with urlopen(Request(url,headers={"User-Agent":"BTC-Intelligence-research/1.0"}),timeout=20) as f:
                    data=json.load(f)
                if str(data.get("code"))!="0" or not data.get("data"):
                    raise ValueError(str(data)[:200])
                break
            except (OSError,ValueError):
                if attempt==3: raise
                time.sleep(2**attempt)
        last=cursor
        for row in data["data"]:
            t=int(row[0])//1000
            if len(row)<9 or str(row[8])!="1" or t>=last or t%S:
                raise ValueError("invalid closed candle chronology")
            last=t
            if t>=lower:
                o,h,l,c=map(float,row[1:5])
                result.append(dict(t=t,o=o,h=h,l=l,c=c))
        if last>=cursor:raise ValueError("stalled cursor")
        cursor=last
        time.sleep(.25)
    return validate_history(result[::-1],lower,end,S)

def aggregate(rows,step):
    groups={}
    for b in rows:
        groups.setdefault(b["t"]//step*step,[]).append(b)
    return [dict(t=t,o=seq[0]["o"],h=max(b["h"] for b in seq),
                 l=min(b["l"] for b in seq),c=seq[-1]["c"])
            for t,seq in sorted(groups.items())
            if [b["t"] for b in seq]==list(range(t,t+step,S))]

def pivots(rows,step,depth,direction,at):
    """Diagnostic local swing proxy, independent of production Shift."""
    key="h" if direction=="long" else "l"
    out=[]
    for i in range(depth,len(rows)-depth):
        p=rows[i]; confirmed=rows[i+depth]["t"]+step
        if confirmed>at:break
        v=p[key]; peers=rows[i-depth:i]+rows[i+1:i+depth+1]
        if all(v>b[key] if direction=="long" else v<b[key] for b in peers):
            out.append(dict(level=v,pivot_at=p["t"],confirmed_at=confirmed))
    return out

def shift_after(rows,step,episode,at,depth):
    """Earliest body close through nearest opposite pre-extreme swing.
    Diagnostic only: this pivot proxy is not a replacement of frozen QM.
    """
    direction=episode["direction"];long=direction=="long"
    extreme_open=episode["extreme_open"]
    anchor=extreme_open//step*step
    seq=[b for b in rows if b["t"]+step<=at]
    prior=pivots(seq,step,depth,direction,anchor)
    if not prior:return None
    p=prior[-1]; level=p["level"]
    # No previously broken swing masquerading as a fresh shift.
    through=lambda b:b["c"]>level if long else b["c"]<level
    if any(through(b) for b in seq if p["confirmed_at"]<=b["t"]<anchor):
        return None
    for b in seq:
        if b["t"]<anchor:continue
        if b["l"]<episode["extreme"] if long else b["h"]>episode["extreme"]:
            return None
        if through(b):
            return dict(tf="15m" if step==900 else "1h",direction=direction,
                touch_at=anchor,extreme=episode["extreme"],shift_close=b["t"]+step,
                swing_level=level,shift_price=b["c"],pivot_depth=depth)
    return None

def midpoint_evidence(rows, step, bounds, at):
    """Causal, scale-free observations; no tuned pass threshold.
    A clean rejection and prolonged chop must not be conflated.
    Evaluate only the period from first correction swing until first excursion.
    Do not use the trade outcome or later bars to grade the initial range.
    """
    lo,hi,mid=bounds["low"],bounds["high"],bounds["mid"]
    width=hi-lo
    sign=1 if bounds["impulse_direction"]=="short" else -1
    seq=[b for b in rows if bounds["first_opposite"]<b["t"] and b["t"]+step<=at]
    path=[]
    for b in seq:
        if b["l"]<lo or b["h"]>hi:break
        path.append(b)
    # First midpoint contact from the correction side. No future bars.
    start=next((i for i,b in enumerate(path) if b["l"]<=mid<=b["h"]),None)
    if start is None:return {"status":"no_midpoint_contact"}
    tail=path[start:]
    close_distance=[sign*(b["c"]-mid)/width for b in tail]
    # A fixed three closed-bar observation window is an engineering probe,
    # not a course rule or a trading filter. Keep full evidence separately.
    sample=tail[:3]
    d=close_distance[:3]
    sides=[1 if x>0 else -1 if x<0 else 0 for x in d]
    nz=[x for x in sides if x]
    crossings=sum(a!=b for a,b in zip(nz,nz[1:]))
    return dict(status="observed",first_touch_at=tail[0]["t"]+step,
        observed_bars=len(sample),window_complete=len(sample)==3,
        first_close_distance=d[0],max_rejection=max(d),
        max_opposite_excursion=max(0.,-min(d)),
        midpoint_overlap_bars=sum(b["l"]<=mid<=b["h"] for b in sample),
        close_side_crossings=crossings,
        last_close_distance=d[-1])

def midpoint_history(rows, step, bounds, at):
    """Observe multiple midpoint visits, not perfection on every candle.
    A visit is a contiguous run of candles overlapping the midpoint.
    A departure is observed only when a subsequent closed candle no longer
    overlaps it. Same-side departure is reaction evidence, opposite-side
    departure is passage. An unfinished visit is not a failure.
    Counts are descriptive, never a mandatory setup gate.
    """
    lo,hi,mid=bounds["low"],bounds["high"],bounds["mid"]
    seq=[b for b in rows if b["t"]>bounds["first_opposite"] and b["t"]+step<=at]
    visits=[]; active=None; side=None; width=hi-lo
    for b in seq:
        if b["l"]<lo or b["h"]>hi:
            # Stop before the first excursion. Do not grade the range with
            # information from the trade or its eventual outcome.
            break
        if b["l"]<=mid<=b["h"]:
            if active is None:
                active=dict(start=b["t"],approach=side,bars=0)
            active["bars"]+=1
        else:
            departure=1 if b["l"]>mid else -1
            if active is not None:
                approach=active["approach"]
                kind="unknown" if approach is None else ("reaction" if approach==departure else "passage")
                visits.append(dict(active,departure=departure,kind=kind,
                    confirmed_at=b["t"]+step,distance=abs(b["c"]-mid)/width))
                active=None
            side=departure
    reaction=sum(v["kind"]=="reaction" for v in visits)
    passage=sum(v["kind"]=="passage" for v in visits)
    known=reaction+passage
    return dict(reactions=reaction,passages=passage,known_visits=known,
        reaction_share=reaction/known if known else None,
        majority_reaction=reaction>passage if known else None,
        unknown_visits=sum(v["kind"]=="unknown" for v in visits),
        unfinished_visit=active is not None,visits=visits,
        interpretation="context_only_not_a_veto")

def check_midpoint_history():
    def bar(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    bounds=dict(low=0,high=100,mid=50,first_opposite=0)
    # Two imperfect reactions and one passage; last visit still forming.
    seq=[bar(1,60,70,65),bar(2,48,65,49),bar(3,55,70,60),
         bar(4,49,61,51),bar(5,55,65,59),bar(6,48,59,49),
         bar(7,35,45,40),bar(8,45,55,52)]
    q=midpoint_history(seq,1,bounds,9)
    assert q["reactions"]==2 and q["passages"]==1 and q["majority_reaction"]
    assert q["unfinished_visit"] and q["reaction_share"]==2/3
    assert midpoint_history(seq,1,bounds,4)==midpoint_history(seq[:3],1,bounds,4)
    assert midpoint_history([],1,bounds,9)["reaction_share"] is None
    mirror=[bar(b["t"],100-b["h"],100-b["l"],100-b["c"]) for b in seq]
    m=midpoint_history(mirror,1,bounds,9)
    assert (m["reactions"],m["passages"])==(2,1)

def check_midpoint_evidence():
    bounds=dict(low=0,high=100,mid=50,first_opposite=0,impulse_direction="short")
    def bar(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    clean=[bar(1,48,70,64),bar(2,60,80,75),bar(3,72,90,85)]
    chop=[bar(1,48,55,51),bar(2,45,53,48),bar(3,47,55,52)]
    a=midpoint_evidence(clean,1,bounds,4)
    b=midpoint_evidence(chop,1,bounds,4)
    assert a["max_rejection"]>b["max_rejection"]
    assert a["midpoint_overlap_bars"]<b["midpoint_overlap_bars"]
    assert a["close_side_crossings"]<b["close_side_crossings"]
    assert midpoint_evidence(clean,1,bounds,2)["observed_bars"]==1
    assert midpoint_evidence(clean,1,bounds,2)==midpoint_evidence(clean[:1],1,bounds,2)
    mirror=lambda b:dict(t=b["t"],l=100-b["h"],h=100-b["l"],c=100-b["c"],o=100-b["o"])
    assert a==midpoint_evidence([mirror(x) for x in clean],1,
        dict(bounds,impulse_direction="long"),4)

def correction_end(seq, step, p, first, internal, down):
    """Experimental correction-end proxy: internal BOS, not first micro-pivot.
    After an impulse endpoint track the correction extreme until a fresh
    body close breaks a confirmed internal swing in the impulse direction.
    Only information available at that close is used. Not a production gate.
    """
    extreme=None
    key="h" if down else "l"
    prior=None
    swings=[x for x in internal if x["pivot_at"]>first["pivot_at"]]
    for bar in seq:
        t=bar["t"]
        if t<=p["pivot_at"]:continue
        if bar["l"]<p["level"] if down else bar["h"]>p["level"]:
            return None
        if extreme is None or (bar[key]>extreme["level"] if down else bar[key]<extreme["level"]):
            extreme=dict(level=bar[key],pivot_at=t)
        # Break bar must not also set the correction extreme: OHLC ordering
        # would be ambiguous. Internal swing must precede the correction end.
        refs=[x for x in swings if x["confirmed_at"]<=t and
              x["pivot_at"]<extreme["pivot_at"]]
        if refs and prior is not None and extreme["pivot_at"]<t and first["confirmed_at"]<=t:
            q=refs[-1]
            through=lambda v:v<q["level"] if down else v>q["level"]
            if not through(prior["c"]) and through(bar["c"]):
                lo,hi=sorted((p["level"],extreme["level"]))
                if hi>lo and (down and extreme["level"]>p["level"] or not down and extreme["level"]<p["level"]):
                    return dict(low=lo,high=hi,mid=(lo+hi)/2,
                        confirmed_at=max(p["confirmed_at"],t+step),
                        impulse_end=p["pivot_at"],first_opposite=extreme["pivot_at"],
                        first_local_opposite=first["pivot_at"],correction_bos_level=q["level"],
                        reaction_open=None,impulse_direction="short" if down else "long",
                        method="structural_correction_bos")
        prior=bar
    return None

def check_correction_end():
    def bar(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    seq=[bar(1,70,90,76),bar(2,75,88,82),bar(3,60,81,65),
         bar(4,62,86,85)]
    p=dict(level=100,pivot_at=0,confirmed_at=1)
    first=dict(level=70,pivot_at=1,confirmed_at=2)
    internal=[dict(level=83,pivot_at=2,confirmed_at=3)]
    out=correction_end(seq,1,p,first,internal,False)
    assert out and out["low"]==60 and out["high"]==100 and out["confirmed_at"]==5
    assert correction_end(seq[:3],1,p,first,internal,False) is None
    mirror=lambda x:dict(x,level=100-x["level"])
    mirrored=[bar(x["t"],100-x["h"],100-x["l"],100-x["c"]) for x in seq]
    q=correction_end(mirrored,1,mirror(p),mirror(first),[mirror(x) for x in internal],True)
    assert q and q["low"]==0 and q["high"]==40 and q["confirmed_at"]==5
    assert correction_end(seq[:3]+[bar(4,55,86,85)],1,p,first,internal,False) is None
    assert correction_end(seq[:3]+[bar(4,62,86,82)],1,p,first,internal,False) is None

def range_hypotheses(bars, step, at):
    seq = closed(bars, step, at)
    highs = confirmed_pivots(seq, step, "long", at)
    lows = confirmed_pivots(seq, step, "short", at)
    candidates = []
    for down, ends, opposite in ((True, lows, highs), (False, highs, lows)):
        for p in ends:
            before = [x for x in opposite if x["pivot_at"] < p["pivot_at"]]
            after = [x for x in opposite if x["pivot_at"] > p["pivot_at"]]
            if not before or not after:
                continue
            origin, q = before[-1], after[0]
            prev = [x for x in ends if x["pivot_at"] < origin["pivot_at"]]
            if not prev:
                continue
            ref = prev[-1]
            if not any(origin["pivot_at"] < b["t"] <= p["pivot_at"]
                       and ref["confirmed_at"] <= b["t"]
                       and (b["c"] < ref["level"] if down else b["c"] > ref["level"])
                       for b in seq):
                continue
            structural=correction_end(seq,step,p,q,ends,down)
            if structural and structural['confirmed_at']<=at:
                candidates.append(structural)
            lo, hi = sorted((p["level"], q["level"]))
            if not lo < hi or (down and p["level"] >= q["level"]) or (not down and p["level"] <= q["level"]):
                continue
            mid = (lo + hi) / 2
            # First opposite swing remains fixed; don't move it to later pivots.
            if any(b["l"] < lo or b["h"] > hi for b in seq
                   if p["pivot_at"] < b["t"] <= q["pivot_at"]):
                continue
            for b in seq:
                if b["t"] <= q["pivot_at"]:
                    continue
                if b["l"] < lo or b["h"] > hi:
                    break
                reaction = b["l"] <= mid < b["c"] if down else b["h"] >= mid > b["c"]
                if not reaction:
                    continue
                confirmed = max(p["confirmed_at"], q["confirmed_at"], b["t"] + step)
                if confirmed > at:
                    break
                if any(x["l"] < lo or x["h"] > hi for x in seq
                       if b["t"] < x["t"] < confirmed):
                    break
                candidates.append(dict(low=lo, high=hi, mid=mid, confirmed_at=confirmed,
                    impulse_end=p["pivot_at"], first_opposite=q["pivot_at"],
                    reaction_open=b["t"], impulse_direction="short" if down else "long", method="first_local_pivot"))
                break
    # Keep all causally confirmed bounds; newer nested structure must not erase
    # a parent range. These are hypotheses, not automatic valid trade ranges.
    unique = {(x['low'], x['high'], x['impulse_end'], x['first_opposite'], x['method']): x
              for x in candidates}
    return sorted(unique.values(), key=lambda x: (x['confirmed_at'], x['impulse_end']))


def route_context(bounds, episode, shift, bars, at, external_poi=None):
    """Separate chronological route evidence, not an order or a trading gate.
    external_poi=True means independently observed pre-existing external POI;
    None is unknown, not proof of absence. Shift is a diagnostic LTF proxy.
    A conservative retest is recorded separately from the reclaim candle.
    """
    lo,hi=bounds["low"],bounds["high"]
    long=episode["direction"]=="long"
    edge=lo if long else hi
    seq=[b for b in bars if episode["sweep_open"]<=b["t"] and b["t"]+S<=at]
    result=dict(route="PENDING",poi_evidence=external_poi,shift_proxy=True,
                retest_close=None,execution_validated=False)
    if not seq or shift["direction"]!=episode["direction"] or shift["shift_close"]>at:
        return result
    c=seq[-1]["c"]
    outside=(c<edge if long else c>edge)
    shift_outside=shift["shift_price"]<edge if long else shift["shift_price"]>edge
    if outside and shift_outside and episode["reclaim_close"] is None:
        result["route"]="AGGRESSIVE_POI_PROXY" if external_poi is True else "AGGRESSIVE_POI_UNVERIFIED"
        return result
    reclaim=episode["reclaim_close"]
    if reclaim is None or not lo<c<hi:return result
    result["route"]="CONSERVATIVE_RECLAIM_WAIT_RETEST"
    # A return close is not also its own retest. Require an observable
    # separate boundary touch, inside close, after reclaim and Shift.
    # Exact touch is a diagnostic proxy; proximity policy not validated.
    for b in seq:
        if b["t"]<max(reclaim,shift["shift_close"]):continue
        if b["l"]<=edge<=b["h"] and lo<b["c"]<hi:
            result.update(route="CONSERVATIVE_RETEST_PROXY",retest_close=b["t"]+S)
            break
    return result

def fvg_freshness(seq, step, low, high, available_at, cutoff, long):
    """Check closed M15 bars up to the supplied exclusive-open cutoff.
    Full wick fill consumes freshness; partial tests are retained as evidence.
    Missing history is unknown, never fresh by default.
    """
    bars=[b for b in seq if available_at<=b["t"] and b["t"]+step<=cutoff]
    if [b["t"] for b in bars]!=list(range(available_at,cutoff,step)):
        return dict(status="history_unverified")
    depth=0.
    for b in bars:
        if b["c"]<low if long else b["c"]>high:
            return dict(status="body_invalidated")
        penetration=(high-b["l"])/(high-low) if long else (b["h"]-low)/(high-low)
        depth=max(depth,min(1.,max(0.,penetration)))
    return dict(status="consumed" if depth>=1 else "available",prior_fill_fraction=depth)


def reaction_fvg_evidence(seq, low, high, available_at, extreme_open, long):
    """Check current and earlier visits, including the actual reaction candle.
    M15 is the finest historical input in this diagnostic (not M5 parity).
    Contiguous overlap is one visit; later visits must penetrate deeper.
    """
    cutoff=extreme_open+S
    state=fvg_freshness(seq,S,low,high,available_at,cutoff,long)
    if state["status"]!="available":return state
    visits=[]; current=None
    for b in seq:
        if not available_at<=b["t"]<cutoff:continue
        if b["l"]<=high and b["h"]>=low:
            depth=(high-b["l"])/(high-low) if long else (b["h"]-low)/(high-low)
            depth=max(0.,min(1.,depth))
            if current is None:
                current=dict(start=b["t"],end=b["t"]+S,depth=depth)
                visits.append(current)
            else:
                current["end"]=b["t"]+S
                current["depth"]=max(current["depth"],depth)
        else:
            current=None
    if not visits or visits[-1]["end"]!=cutoff:
        return dict(status="no_reaction_touch")
    latest=visits[-1]["depth"]
    prior=max((v["depth"] for v in visits[:-1]),default=None)
    return dict(status="repeat_not_deeper" if prior is not None and latest<=prior else "available",
                test_number=len(visits),current_depth=latest,previous_deepest=prior,
                history_tf="15m",visits=visits)


def check_reaction_fvg_evidence():
    def b(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    rows=[b(0,95,103,101),b(S,101,104,103),b(2*S,93,103,99)]
    assert reaction_fvg_evidence(rows,90,100,0,2*S,True)["status"]=="available"
    assert reaction_fvg_evidence(rows[:2]+[b(2*S,95,103,99)],90,100,0,2*S,True)["status"]=="repeat_not_deeper"
    assert reaction_fvg_evidence(rows[:2]+[b(2*S,90,103,99)],90,100,0,2*S,True)["status"]=="consumed"
    assert reaction_fvg_evidence(rows[:2],90,100,0,2*S,True)["status"]=="history_unverified"
    mirror=[b(x["t"],200-x["h"],200-x["l"],200-x["c"]) for x in rows]
    assert reaction_fvg_evidence(mirror,100,110,0,2*S,False)["status"]=="available"
    assert reaction_fvg_evidence(rows+[b(3*S,80,100,80)],90,100,0,2*S,True)==reaction_fvg_evidence(rows,90,100,0,2*S,True)


def external_fvg_proxy(frames, steps, bounds, episode):
    """Pre-existing external FVG proxy, no future or consumed zone evidence.
    Other POI types remain unknown; strict external geometry is diagnostic.
    """
    long=episode["direction"]=="long"; edge=bounds["low"] if long else bounds["high"]
    sweep=episode["sweep_open"]; extreme=episode["extreme"]
    cutoff=episode["extreme_open"]
    candidates=[]
    for tf in ("1d","4h","1h"):
        step=steps[tf]
        seq=[b for b in frames[tf] if b["t"]+step<=sweep]
        for i in range(len(seq)-1,1,-1):
            a,b,c=seq[i-2:i+1]
            zl,zh=(a["h"],c["l"]) if long else (c["h"],a["l"])
            if not zl<zh or not (zh<=edge if long else zl>=edge):continue
            if not zl<=extreme<=zh:continue
            available=c["t"]+step
            fresh=reaction_fvg_evidence(frames["15m"],zl,zh,available,cutoff,long)
            if fresh["status"]!="available":continue
            candidates.append(dict(tf=tf,kind="FVG",low=zl,high=zh,available_at=available,
                                   freshness=fresh))
    return candidates


def ob_body_status(seq, step, low, high, available_at, cutoff, long):
    """OB body invalidation on closed lower-timeframe bars; missing history is unknown."""
    bars=[b for b in seq if available_at<=b["t"] and b["t"]+step<=cutoff]
    if [b["t"] for b in bars]!=list(range(available_at,cutoff,step)):
        return "history_unverified"
    if any((b["c"]<low if long else b["c"]>high) for b in bars):
        return "body_invalidated"
    return "available"


def external_ifvg_proxy(frames, steps, bounds, episode):
    """IFVG must be inverted before the sweep; freshness is a research proxy."""
    from src.okx_entry_evidence_gate_v1 import prior_poi_zones
    d=episode["direction"];long=d=="long"
    edge=bounds["low"] if long else bounds["high"]
    sweep=episode["sweep_open"];cutoff=episode["extreme_open"]
    candidates=[]
    for tf in ("1d","4h","1h"):
        step=steps[tf]
        seq=[b for b in frames[tf] if b["t"]+step<=sweep]
        for z in reversed(prior_poi_zones(seq,step,sweep,d)):
            if z["kind"]!="IFVG":continue
            lo,hi=z["low"],z["high"]
            if not (lo<hi and lo<=episode["extreme"]<=hi and (hi<=edge if long else lo>=edge)):continue
            fresh=fvg_freshness(frames["15m"],S,lo,hi,z["available_at"],cutoff+S,long)
            if fresh["status"]=="available":
                candidates.append(dict(z,tf=tf,freshness=fresh,quality="research_proxy"))
    return candidates


def external_ob_proxy(frames, steps, bounds, episode):
    """External OB must predate sweep and have formation context.
    Reuses existing research OB definition, not an independent course validation.
    """
    from src.okx_m15_structural_gate import ob_zones
    from src.okx_tda_v19 import qualified_ob
    d=episode["direction"];long=d=="long";edge=bounds["low"] if long else bounds["high"]
    sweep=episode["sweep_open"];cutoff=episode["extreme_open"];extreme=episode["extreme"]
    candidates=[]
    for tf in ("1d","4h","1h"):
        step=steps[tf]
        seq=[b for b in frames[tf] if b["t"]+step<=cutoff]
        for z in reversed(ob_zones(seq,step,sweep,d)):
            lo,hi=z["low"],z["high"]
            if not (lo<hi and lo<=extreme<=hi and (hi<=edge if long else lo>=edge)):continue
            if any((b["c"]<lo if long else b["c"]>hi) for b in seq if b["t"]>=z["available_at"]):continue
            if ob_body_status(frames["15m"],S,lo,hi,z["available_at"],cutoff+S,long)!="available":continue
            context=qualified_ob(z,seq,step)
            if context:
                candidates.append(dict(z,tf=tf,formation_context=context,quality="research_proxy"))
    return candidates


def external_poi_evidence(frames, steps, bounds, episode, providers=None):
    """Retain all qualifying proxies across types and timeframes without ranking.
    Exact duplicates collapse; distinct origins and timeframes remain separate.
    RB/Breaker remain unverified. A proxy is not a validated entry.
    """
    if providers is None:
        providers=(external_fvg_proxy, external_ifvg_proxy, external_ob_proxy)
    evidence=[];seen=set()
    for detector in providers:
        for zone in detector(frames,steps,bounds,episode):
            key=(zone["kind"],zone["tf"],zone["available_at"],zone["low"],zone["high"])
            if key not in seen:
                seen.add(key)
                evidence.append(zone)
    return evidence


def check_external_poi_evidence():
    def zone(kind,tf,at=0):
        return dict(kind=kind,tf=tf,available_at=at,low=90,high=100)
    f=zone("FVG","1d");g=zone("FVG","4h");h=zone("FVG","4h",S)
    ob=zone("OB","1h");iv=zone("IFVG","1h")
    def detector(*zones):
        return lambda *args: list(zones)
    result=external_poi_evidence({}, {}, {}, {},
        (detector(f,g,h,f),detector(),detector(ob,iv,g)))
    assert result==[f,g,h,ob,iv]
    assert external_poi_evidence({}, {}, {}, {},(detector(),))==[]
    assert external_poi_evidence({}, {}, {}, {},(detector(ob),detector(iv),detector(f)))==[ob,iv,f]
    # Synthetic equal-step frames isolate retention and reaction freshness.
    # This checks detector behavior, not actual HTF market geometry.
    def b(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    history=[b(0,85,90,88),b(S,89,105,102),b(2*S,100,110,105),b(3*S,95,108,104)]
    frames={tf:history for tf in ("1d","4h","1h","15m")}
    steps={tf:S for tf in frames}
    episode=dict(direction="long",sweep_open=3*S,extreme_open=3*S,extreme=95)
    candidates=external_fvg_proxy(frames,steps,dict(low=105,high=130),episode)
    assert [z["tf"] for z in candidates]==["1d","4h","1h"]
    frames["15m"]=history[:3]+[b(3*S,90,108,104)]
    assert external_fvg_proxy(frames,steps,dict(low=105,high=130),episode)==[]


def fta_context(frames, steps, direction, price, target_edge, at):
    """Opposing FVG/qualified OB evidence as of observation, not executed entry.
    Report each TF separately; never infer that absent proxy means no FTA.
    """
    from src.okx_m15_structural_gate import ob_zones
    from src.okx_tda_v19 import qualified_ob
    from src.okx_entry_evidence_gate_v1 import prior_poi_zones
    long=direction=="long";opp="short" if long else "long";out={}
    for tf in ("15m","1h","4h","1d"):
        step=steps[tf]
        seq=[b for b in frames[tf] if b["t"]+step<=at]
        candidates=[]
        def record(lo,hi,kind,available,z=None):
            if not lo<hi:return
            inside=lo<=price<=hi
            near=lo if long else hi
            distance=0. if inside else (near-price if long else price-near)
            if distance<0:return
            if not inside and (near>target_edge if long else near<target_edge):return
            candidates.append(dict(low=lo,high=hi,kind=kind,available_at=available,
                                   distance=distance,inside=inside,raw=z))
        for i in range(2,len(seq)):
            a,b,c=seq[i-2:i+1]
            lo,hi=(c["h"],a["l"]) if long else (a["h"],c["l"])
            record(lo,hi,"FVG",c["t"]+step)
        for z in prior_poi_zones(seq,step,at,opp):
            if z["kind"]=="IFVG":record(z["low"],z["high"],"IFVG",z["available_at"])
        for z in ob_zones(seq,step,at,opp):
            record(z["low"],z["high"],"OB",z["available_at"],z)
        found=None
        for z in sorted(candidates,key=lambda x:(x["distance"],-x["available_at"])):
            if z["kind"] in ("FVG","IFVG"):
                if fvg_freshness(frames["15m"],S,z["low"],z["high"],z["available_at"],at,not long)["status"]!="available":continue
            else:
                if ob_body_status(frames["15m"],S,z["low"],z["high"],z["available_at"],at,not long)!="available":continue
                context=qualified_ob(z["raw"],seq,step)
                if not context:continue
                z["formation_context"]=context
            z.pop("raw",None)
            found=z;break
        out[tf]=found
    return dict(observed_price=price,at=at,opposing=out,
                status="diagnostic_not_entry_or_fta_validated",
                missing_types=["RB","Breaker"])


def group_route_evidence(events):
    """Collapse duplicate observations of one direction/extreme/route.
    This is not a trade count or a rule that chooses among competing ranges.
    Preserve the provenance of each observation; different extremes may still
    belong to the same trade thesis and need a later execution policy.
    """
    groups={}
    for e in sorted(events,key=lambda e:e["at"]):
        ep=e["episode"]; route=e["route"]["route"]
        key=(ep["direction"],ep["extreme_open"],ep["extreme"],route)
        if key not in groups:
            groups[key]=dict(direction=key[0],extreme_open=key[1],extreme=key[2],
                             route=route,first_observed_at=e["at"],observations=[])
        groups[key]["observations"].append(e)
    return list(groups.values())


def attach_group_fta(groups, frames, steps, evaluator=None):
    """Evaluate every distinct causal observation and target, not just the first.
    Cache identical inputs across overlapping range hypotheses. Diagnostic only:
    observed close is not an executable entry, and RB/Breaker remain unknown.
    """
    if evaluator is None:
        evaluator=fta_context
    closes={b["t"]+steps["15m"]:b["c"] for b in frames["15m"]}
    cache={};counts={}
    for g in groups:
        if g["route"] not in ("AGGRESSIVE_POI_PROXY","CONSERVATIVE_RETEST_PROXY"):
            continue
        g["fta_by_observation"]=[]
        seen=set()
        for ev in g["observations"]:
            at=ev["at"];bounds=ev["bounds"];direction=g["direction"]
            edge=bounds["high"] if direction=="long" else bounds["low"]
            key=(direction,at,edge)
            if key not in cache:
                cache[key]=(evaluator(frames,steps,direction,closes[at],edge,at)
                    if at in closes else dict(status="history_unverified",opposing={}))
            evidence=cache[key]
            ev["fta_at_observation"]=evidence
            if key in seen:continue
            seen.add(key)
            g["fta_by_observation"].append(dict(at=at,target_edge=edge,evidence=evidence))
            for tf,z in evidence["opposing"].items():
                if z:
                    k=tf+("/inside" if z["inside"] else "/ahead")
                    counts[k]=counts.get(k,0)+1
        if g["fta_by_observation"]:
            g["fta_at_first_observation"]=g["fta_by_observation"][0]["evidence"]
    return counts


def check_group_fta():
    calls=[]
    def evaluate(frames,steps,direction,price,edge,at):
        calls.append((direction,price,edge,at))
        return dict(status="diagnostic",opposing={"1d":{"inside":False,"edge":edge}})
    def event(at,high):
        return dict(at=at,bounds=dict(low=90,high=high))
    a,b,c,d=event(S,110),event(S,120),event(2*S,120),event(S,110)
    missing=event(3*S,120)
    group=dict(route="AGGRESSIVE_POI_PROXY",direction="long",observations=[a,b,c,d,missing])
    ignored=dict(route="PENDING",direction="long",observations=[event(S,130)])
    counts=attach_group_fta([group,ignored],{"15m":[dict(t=0,c=100),dict(t=S,c=105)]},
                            {"15m":S},evaluate)
    assert calls==[("long",100,110,S),("long",100,120,S),("long",105,120,2*S)]
    assert counts=={"1d/ahead":3}
    assert len(group["fta_by_observation"])==4
    assert a["fta_at_observation"]==d["fta_at_observation"]
    assert b["fta_at_observation"]["opposing"]["1d"]["edge"]==120
    assert missing["fta_at_observation"]["status"]=="history_unverified"
    assert "fta_by_observation" not in ignored


def check_freshness_and_grouping():
    def bar(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    partial=[bar(0,95,101,99)]
    assert ob_body_status(partial,S,90,100,0,S,True)=="available"
    assert ob_body_status([bar(0,89,101,89)],S,90,100,0,S,True)=="body_invalidated"
    assert ob_body_status([bar(0,99,112,111)],S,100,110,0,S,False)=="body_invalidated"
    assert ob_body_status([],S,90,100,0,S,True)=="history_unverified"
    assert ob_body_status(partial+[bar(S,80,100,80)],S,90,100,0,S,True)=="available"
    # At reaction close, invalidation on the reaction candle must be visible.
    assert ob_body_status(partial+[bar(S,80,100,80)],S,90,100,0,2*S,True)=="body_invalidated"
    assert ob_body_status([bar(0,99,105,101),bar(S,99,112,111)],S,100,110,0,2*S,False)=="body_invalidated"
    ep=dict(direction="long",sweep_open=0,extreme_open=S,extreme=95)
    assert poi_evidence_key(("4h",),ep)!=poi_evidence_key(("4h",),dict(ep,extreme_open=2*S))
    assert poi_evidence_key(("4h",),ep)==poi_evidence_key(("4h",),dict(ep))
    assert fvg_freshness(partial,S,90,100,0,S,True)==dict(status="available",prior_fill_fraction=.5)
    assert fvg_freshness([bar(0,90,101,99)],S,90,100,0,S,True)["status"]=="consumed"
    assert fvg_freshness([bar(0,89,101,89)],S,90,100,0,S,True)["status"]=="body_invalidated"
    assert fvg_freshness([],S,90,100,0,S,True)["status"]=="history_unverified"
    assert fvg_freshness(partial+[bar(S,80,100,99)],S,90,100,0,S,True)["status"]=="available"
    assert fvg_freshness([bar(0,99,105,101)],S,100,110,0,S,False)["prior_fill_fraction"]==.5
    e=dict(at=S,episode=dict(direction="long",extreme_open=0,extreme=95),
           route=dict(route="AGGRESSIVE_POI_PROXY"),range_tf="4h")
    g=group_route_evidence([dict(e,at=2*S,range_tf="1d"),e,
                            dict(e,route=dict(route="CONSERVATIVE_RETEST_PROXY"))])
    assert len(g)==2 and len(g[0]["observations"])==2 and g[0]["first_observed_at"]==S


def check_route_context():
    bounds=dict(low=100,high=120)
    def bar(t,l,h,c):return dict(t=t,l=l,h=h,c=c,o=c)
    e=dict(direction="long",sweep_open=0,reclaim_close=None,extreme=95)
    q=dict(direction="long",shift_close=S,shift_price=98)
    rows=[bar(0,95,99,98)]
    assert route_context(bounds,e,q,rows,S,True)["route"]=="AGGRESSIVE_POI_PROXY"
    assert route_context(bounds,e,q,rows,S,None)["route"]=="AGGRESSIVE_POI_UNVERIFIED"
    assert route_context(bounds,e,q,rows,0,True)["route"]=="PENDING"
    rows+= [bar(S,98,104,103),bar(2*S,100,106,105)]
    e=dict(e,reclaim_close=2*S)
    assert route_context(bounds,e,q,rows,2*S)["route"]=="CONSERVATIVE_RECLAIM_WAIT_RETEST"
    assert route_context(bounds,e,q,rows,3*S)["route"]=="CONSERVATIVE_RETEST_PROXY"
    mirror=[bar(b["t"],220-b["h"],220-b["l"],220-b["c"]) for b in rows]
    assert route_context(bounds,dict(e,direction="short"),dict(q,direction="short",shift_price=122),mirror,3*S)["route"]=="CONSERVATIVE_RETEST_PROXY"
    assert route_context(bounds,dict(e,direction="short",reclaim_close=None),dict(q,direction="short",shift_price=122),mirror,S,True)["route"]=="AGGRESSIVE_POI_PROXY"

def poi_evidence_key(rid, episode):
    """A repeated price at a later extreme has a different freshness history."""
    return (rid,episode["direction"],episode["sweep_open"],episode["extreme_open"],episode["extreme"])


def recognize(rows,start,end):
    frames={"15m":rows,"1h":aggregate(rows,3600),"4h":aggregate(rows,14400),
            "1d":aggregate(rows,DAY)}
    opens={k:[b["t"] for b in v] for k,v in frames.items()}
    steps={"15m":900,"1h":3600,"4h":14400,"1d":DAY}
    cache={};found={};range_changes=[];seen_ranges=set();phases={};route_events={};poi_cache={}
    for at in range(start+S,end+1,S):
        shift_cache={}
        for tf in ("4h","1d"):
            step=steps[tf]
            n=bisect.bisect_right(opens[tf],at-step)
            key=(tf,n)
            if key not in cache:
                cache[key]=range_hypotheses(frames[tf][:n],step,at)
            # A range is fixed by its original impulse and first opposite swing.
            # Never select solely by recency or by matching reference labels.
            # Structural retirement and quality of the 0.5 reaction are not
            # yet validated; retain hypotheses for diagnostic comparison only.
            for bounds in cache[key]:
                rid=(tf,bounds["low"],bounds["high"],bounds["impulse_end"],
                     bounds["first_opposite"],bounds["confirmed_at"],bounds["method"])
                if rid not in seen_ranges:
                    range_changes.append(dict(at=at,tf=tf,bounds=bounds))
                    seen_ranges.add(rid)
                i=bisect.bisect_left(opens["15m"],bounds["confirmed_at"])
                j=bisect.bisect_right(opens["15m"],at-S)
                state=episodes(bounds,rows[i:j],S,at)
                phase=state["phase"];phases[phase]=phases.get(phase,0)+1
                e=state["current"]
                if not e or e["extreme_open"]<start:continue
                for shift_tf in ("15m","1h"):
                    for depth in (1,2):
                        sk=(e["direction"],e["extreme_open"],e["extreme"],shift_tf,depth)
                        if sk not in shift_cache:
                            shift_cache[sk]=shift_after(frames[shift_tf],steps[shift_tf],e,at,depth)
                        q=shift_cache[sk]
                        if not q:continue
                        k=(rid,e["extreme_open"],shift_tf,depth,q["shift_close"])
                        pk=poi_evidence_key(rid,e)
                        if pk not in poi_cache:
                            poi_cache[pk]=external_poi_evidence(frames,steps,bounds,e)
                        zones=poi_cache[pk]
                        # Retain legacy representative for artifact compatibility only.
                        zone=zones[0] if zones else None
                        ri=bisect.bisect_left(opens["15m"],e["sweep_open"])
                        route=route_context(bounds,e,q,rows[ri:j],at,True if zone else None)
                        rk=(k,route["route"])
                        if rk not in route_events:
                            route_events[rk]=dict(at=at,range_tf=tf,shift_tf=shift_tf,episode=e.copy(),bounds=bounds,route=route,external_poi=zone,external_poi_candidates=zones,shift=q.copy())
                        if k not in found:
                            found[k]=dict(observed_at=at,range_tf=tf,bounds=bounds,
                                episode=e.copy(),shift=q,phase=phase,
                                midpoint=midpoint_evidence(frames[tf][:n],step,bounds,e["sweep_open"]),
                                midpoint_history=midpoint_history(frames[tf][:n],step,bounds,e["sweep_open"]))
    return dict(range_changes=range_changes,recognitions=list(found.values()),phases=phases,route_events=list(route_events.values()))


def price_scale_audit(rows, start, end, original, factor):
    """Replay identical OHLC geometry in different price units.
    Labels and symbol are not inputs to either recognition.
    Power-of-two scaling avoids introducing floating-point tick artifacts.
    """
    if factor<=0:raise ValueError("positive scale required")
    scaled=[dict(b,**{k:b[k]*factor for k in ("o","h","l","c")}) for b in rows]
    replay=recognize(scaled,start,end)
    def signature(result, divisor):
        def value(x):return round(x/divisor,12)
        return sorted((r["range_tf"],r["shift"]["tf"],r["shift"]["pivot_depth"],
            r["bounds"]["method"],r["bounds"]["impulse_end"],r["bounds"]["first_opposite"],
            r["bounds"]["confirmed_at"],value(r["bounds"]["low"]),value(r["bounds"]["high"]),
            r["episode"]["direction"],r["episode"]["extreme_open"],value(r["episode"]["extreme"]),
            r["observed_at"],r["shift"]["shift_close"],value(r["shift"]["shift_price"]),
            value(r["shift"]["swing_level"]),r["phase"]) for r in result["recognitions"])
    a,b=signature(original,1.),signature(replay,factor)
    def route_signature(result,divisor):
        return sorted((e["at"],e["range_tf"],e["shift_tf"],e["episode"]["direction"],
                       e["episode"]["extreme_open"],round(e["episode"]["extreme"]/divisor,12),
                       round(e["bounds"]["low"]/divisor,12),round(e["bounds"]["high"]/divisor,12),
                       e["route"]["route"],(e.get("external_poi") or {}).get("kind","none"),
                       tuple(sorted((z["kind"],z.get("tf",""),z["available_at"],
                                     round(z["low"]/divisor,12),round(z["high"]/divisor,12))
                                    for z in e.get("external_poi_candidates",[]))))
                      for e in result["route_events"])
    same_routes=route_signature(original,1.)==route_signature(replay,factor)
    return dict(factor=factor,original_count=len(a),scaled_count=len(b),identical_routes=same_routes,
        identical_recognitions=a==b,identical_phase_counts=original["phases"]==replay["phases"],
        status="PASS" if a==b and same_routes and original["phases"]==replay["phases"] else "FAIL")

def range_choice_diagnostic(recognitions):
    """Compare only hypotheses observed at the same time for the same sweep/TF.
    No reference labels, returns or future observations. Midpoint reaction share
    and evidence count are exploratory, not a validated selection rule.
    """
    groups={}
    for r in recognitions:
        b,e=r["bounds"],r["episode"]
        key=(r["observed_at"],r["range_tf"],e["direction"],e["extreme_open"],e["extreme"])
        identity=(b["low"],b["high"],b["impulse_end"],b["first_opposite"])
        groups.setdefault(key,{})[identity]=dict(bounds=list(identity),
            known=r["midpoint_history"]["known_visits"],
            share=r["midpoint_history"]["reaction_share"])
    result=[]
    for key,choices in groups.items():
        candidates=sorted(choices.values(),key=lambda x:x["bounds"])
        if len(candidates)<2:
            continue
        comparable=[x for x in candidates if x["known"]>0 and x["share"] is not None]
        def dominates(a,b):
            return (a["known"]>=b["known"] and a["share"]>=b["share"]
                    and (a["known"]>b["known"] or a["share"]>b["share"]))
        frontier=[x for x in comparable if not any(dominates(y,x) for y in comparable)]
        state=("INSUFFICIENT_EVIDENCE" if len(comparable)!=len(candidates)
               else "UNIQUE_MIDPOINT_FRONTIER" if len(frontier)==1 else "AMBIGUOUS")
        result.append(dict(observed_at=key[0],range_tf=key[1],direction=key[2],
            extreme_open=key[3],extreme=key[4],status=state,
            candidates=candidates,frontier=frontier,trade_selection_allowed=False))
    return result


def check_range_choice_diagnostic():
    def case(low,known,share,at=900):
        return dict(observed_at=at,range_tf="4h",bounds=dict(low=low,high=110,
            impulse_end=0,first_opposite=1),
            episode=dict(direction="long",extreme_open=0,extreme=80),
            midpoint_history=dict(known_visits=known,reaction_share=share))
    a,b=case(90,4,.75),case(95,2,.5)
    out=range_choice_diagnostic([a,b,a])
    assert len(out)==1 and len(out[0]["candidates"])==2
    assert out[0]["status"]=="UNIQUE_MIDPOINT_FRONTIER" and out[0]["frontier"][0]["bounds"][0]==90
    assert out==range_choice_diagnostic([b,a])
    assert range_choice_diagnostic([a,case(95,0,None)])[0]["status"]=="INSUFFICIENT_EVIDENCE"
    assert range_choice_diagnostic([a,case(95,2,1.)])[0]["status"]=="AMBIGUOUS"
    assert range_choice_diagnostic([a,case(95,2,.5,1800)])==[]


def compare(result,ref):
    # Report continuous errors instead of tuning thresholds to these examples.
    rows=[]
    for r in result["recognitions"]:
        if r["shift"]["direction"]!=ref["direction"]:continue
        b=r["bounds"]; e=r["episode"]
        rows.append(dict(observed_at=r["observed_at"],range_tf=r["range_tf"],
            shift_tf=r["shift"]["tf"],method=b["method"],pivot_depth=r["shift"]["pivot_depth"],
            low_error_pct=100*(b["low"]/ref["low"]-1),
            high_error_pct=100*(b["high"]/ref["high"]-1),
            extreme_error_pct=100*(e["extreme"]/ref["extreme"]-1),
            shift_close_vs_reference_entry_pct=100*(r["shift"]["shift_price"]/ref["entry"]-1),
            expected_shift_tf_match=r["shift"]["tf"]==ref["shift_tf"],
            midpoint=r["midpoint"],midpoint_history={k:v for k,v in r["midpoint_history"].items() if k!="visits"}))
    return rows

def main():
    check_range_choice_diagnostic()
    print('RANGE_CHOICE_DIAGNOSTIC_SELF_CHECK passed',flush=True)
    check_route_context()
    check_group_fta()
    print('GROUP_FTA_SELF_CHECK passed',flush=True)
    check_external_poi_evidence()
    print("EXTERNAL_POI_EVIDENCE_SELF_CHECK passed",flush=True)
    check_freshness_and_grouping()
    check_reaction_fvg_evidence()
    print('REACTION_FVG_SELF_CHECK passed',flush=True)
    print('FVG_FRESHNESS_AND_GROUPING_SELF_CHECK passed',flush=True)
    print('ROUTE_CONTEXT_SELF_CHECK passed',flush=True)
    check_midpoint_evidence()
    check_midpoint_history()
    print('MIDPOINT_HISTORY_SELF_CHECK passed',flush=True)
    check_correction_end()
    print("CORRECTION_END_SELF_CHECK passed",flush=True)
    print("MIDPOINT_DIAGNOSTIC_SELF_CHECK passed",flush=True)
    ROOT.mkdir(parents=True,exist_ok=True)
    summary=[]
    for case in CASES:
        start,end=ts(case["start"]),ts(case["end"])
        try:
            rows=fetch(case["symbol"],start-60*DAY,end)
            observed=recognize(rows,start,end)
            # Audit before exposing the reference to the evaluator.
            scale=price_scale_audit(rows,start,end,observed,2.**(-17 if rows[0]['c']>100 else 17)) if "low" in case["reference"] else {"status":"NOT_REPEATED"}
            print('PRICE_SCALE_AUDIT',json.dumps(dict(case=case['name'],**scale)),flush=True)
            counts={}
            for event in observed["route_events"]:
                route=event["route"]["route"];counts[route]=counts.get(route,0)+1
            print("ROUTE_CONTEXT_COUNTS",json.dumps(dict(case=case["name"],counts=counts)),flush=True)
            groups=group_route_evidence(observed["route_events"])
            grouped_counts={}
            for g in groups:
                k=g["route"];grouped_counts[k]=grouped_counts.get(k,0)+1
            print("GROUPED_ROUTE_EVIDENCE",json.dumps(dict(case=case["name"],counts=grouped_counts)),flush=True)
            # FTA is evaluated at each distinct causal observation and target.
            frames={"15m":rows,"1h":aggregate(rows,3600),"4h":aggregate(rows,14400),"1d":aggregate(rows,DAY)}
            fta_counts=attach_group_fta(groups,frames,{"15m":S,"1h":3600,"4h":14400,"1d":DAY})
            print("FTA_CONTEXT_COUNTS",json.dumps(dict(case=case["name"],counts=fta_counts)),flush=True)
            poi_type_counts={}
            for g in groups:
                kinds={z["kind"] for ev in g["observations"]
                       for z in ev.get("external_poi_candidates",[])}
                for kind in kinds:
                    poi_type_counts[kind]=poi_type_counts.get(kind,0)+1
            print("EXTERNAL_POI_GROUP_TYPE_COUNTS",json.dumps(dict(case=case["name"],counts=poi_type_counts)),flush=True)
            observed["route_groups"]=groups
            observed["range_choice_diagnostic"]=range_choice_diagnostic(observed["recognitions"])
            choice_counts={}
            for item in observed["range_choice_diagnostic"]:
                k=item["status"];choice_counts[k]=choice_counts.get(k,0)+1
            print("RANGE_CHOICE_COUNTS",json.dumps(dict(case=case["name"],counts=choice_counts)),flush=True)
            ref=case["reference"]
            errors=compare(observed,ref) if "low" in ref else []
            sparse=dict(
                direction_matches=sum(r["episode"]["direction"]==ref["direction"] for r in observed["recognitions"]),
                direction_and_tf_matches=sum(r["episode"]["direction"]==ref["direction"] and
                    ("shift_tf" not in ref or r["shift"]["tf"]==ref["shift_tf"]) and
                    ("range_tf" not in ref or r["range_tf"]==ref["range_tf"]) for r in observed["recognitions"]),
                status="SPARSE_LABELS_NOT_VALIDATED" if "low" not in ref else "GEOMETRY_AUDIT_ONLY")
            print("CASE_LABEL_COVERAGE",json.dumps(dict(case=case["name"],**sparse)),flush=True)
            result=dict(case=case,venue="OKX cross-venue proxy",bars=len(rows),
                **observed,comparison=errors,price_scale=scale,label_coverage=sparse,validation="NOT_VALIDATED",
                limitations=["All causally confirmed range hypotheses retained; structural relevance and midpoint reaction quality unvalidated.",
                 "Local pivot proxies not independently validated Shift.",
                 "No POI/FTA/entry/SL/TP decision or negative case validation yet."])
        except (OSError,ValueError) as exc:
            result=dict(case=case,validation="DATA_UNAVAILABLE",error=str(exc))
        (ROOT/(case["name"]+".json")).write_text(json.dumps(result,indent=2,allow_nan=False))
        row=dict(case=case["name"],validation=result["validation"],
                 bars=result.get("bars"),recognitions=len(result.get("recognitions",[])),
                 range_changes=result.get("range_changes"),comparison=result.get("comparison"),error=result.get("error"))
        summary.append(row)
        print("DEVIATION_CASE",json.dumps(dict(case=row["case"],validation=row["validation"],bars=row["bars"],recognitions=row["recognitions"],range_count=len(row["range_changes"] or []),best_joint_geometry=min(row["comparison"] or [], key=lambda x: max(abs(x[k]) for k in ("low_error_pct","high_error_pct","extreme_error_pct")),default=None),comparison_count=len(row["comparison"] or []),by_method={m: min([x for x in row["comparison"] or [] if x["method"]==m and x["range_tf"]=="4h" and x["expected_shift_tf_match"]],key=lambda x:max(abs(x[k]) for k in ("low_error_pct","high_error_pct","extreme_error_pct")),default=None) for m in ("first_local_pivot","structural_correction_bos")},by_range_and_shift={tf+"/"+st: min([x for x in row["comparison"] or [] if x["range_tf"]==tf and x["shift_tf"]==st], key=lambda x:max(abs(x[k]) for k in ("low_error_pct","high_error_pct","extreme_error_pct")),default=None) for tf in ("4h","1d") for st in ("15m","1h")},error=row["error"]),allow_nan=False),flush=True)
    (ROOT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
