"""Closed M15 QM neckline shift, independent of same-bar TV webhooks.
Prospective paper limit candidate route; no execution. M5 checks freshness and prior touches.
OB definition matches baseline research: last opposite candle before a close
beyond the preceding three candles' extreme. Not discretionary OB validation.
"""
import datetime as dt
try:
    from src.okx_market_context_v1 import validate_frame
    from src.okx_entry_evidence_gate_v1 import fresh, prior_poi_zones, structural_plan, fvg_test_depth, VENUE
except ModuleNotFoundError:
    from okx_market_context_v1 import validate_frame
    from okx_entry_evidence_gate_v1 import fresh, prior_poi_zones, structural_plan, fvg_test_depth, VENUE

M15=900
M5=300
LOOKBACK=3*3600

def qm_shifts(bars):
    """First close through neckline after a confirmed swept shoulder/head.
    Two right bars must have closed before the shift; no future pivot at break.
    """
    pivots=[]
    used=set()
    out=[]
    for i,b in enumerate(bars):
        k=i-3
        if k>=2:
            p=bars[k]
            peers=bars[k-2:k]+bars[k+1:k+3]
            hi=all(p["h"]>x["h"] for x in peers)
            lo=all(p["l"]<x["l"] for x in peers)
            if hi!=lo:
                d="H" if hi else "L"
                v=p["h"] if hi else p["l"]
                item=(d,v,p["t"])
                if pivots and pivots[-1][0]==d:
                    if (v>pivots[-1][1] if hi else v<pivots[-1][1]):
                        pivots[-1]=item
                else:pivots.append(item)
        if i==0:continue
        # The last confirmed pivot need not be the head: internal pivots can
        # occur between the sweep and neckline break. Scan recent triples.
        for a,n,h in reversed(list(zip(pivots,pivots[1:],pivots[2:]))[-12:]):
            short=(a[0],n[0],h[0])==("H","L","H") and h[1]>a[1]
            long=(a[0],n[0],h[0])==("L","H","L") and h[1]<a[1]
            if not (short or long):continue
            direction="short" if short else "long"
            key=(direction,h[2],n[2])
            if key in used:continue
            if b["t"]-h[2]>12*3600:continue
            since=[x for x in bars[:i] if x["t"]>h[2]]
            if any((x["h"]>h[1] if short else x["l"]<h[1]) for x in since+[b]):continue
            # Earlier closes through the neckline invalidate a delayed signal.
            if any((x["c"]<n[1] if short else x["c"]>n[1]) for x in since):continue
            if not (bars[i-1]["c"]>=n[1]>b["c"] if short else bars[i-1]["c"]<=n[1]<b["c"]):continue
            used.add(key)
            out.append({"direction":direction,"shoulder":a[1],"neckline":n[1],"head":h[1],
                        "shoulder_open":a[2],"head_open":h[2],"shift_close":b["t"]+M15})
            break
    return out

def ob_zones(bars,step,at,direction):
    short=direction=="short"
    prior=[b for b in bars if b["t"]+step<=at]
    result=[]
    for i in range(3,len(prior)):
        b,a=prior[i],prior[i-1]
        opp=a["c"]>a["o"] if short else a["c"]<a["o"]
        edge=min(x["l"] for x in prior[i-3:i]) if short else max(x["h"] for x in prior[i-3:i])
        if not opp or not (b["c"]<edge if short else b["c"]>edge):continue
        if any((x["c"]>a["h"] if short else x["c"]<a["l"]) for x in prior[i+1:]):continue
        result.append({"direction":direction,"kind":"OB","low":a["l"],"high":a["h"],
                       "formed":a["t"],"available_at":b["t"]+step})
    return result

def session_monitoring_enabled(now):
    """Warsaw-local business days only, independent of UTC and DST."""
    from zoneinfo import ZoneInfo
    return now.astimezone(ZoneInfo("Europe/Warsaw")).weekday()<5


def session_sweep_events(bars, now):
    """Causal Asia sweep -> local M15 body break; FVG is optional context.

    Monday–Friday only; 02–08 / 08–11 Europe/Warsaw session windows.
    The one-left/right pivot is an internal structural level, not external BOS.
    Input must already be verified, contiguous closed M15 bars.
    """
    from zoneinfo import ZoneInfo
    tz=ZoneInfo("Europe/Warsaw")
    day=now.astimezone(tz).date()
    # BTC trades 24/7, but this session-specific entry model is weekdays only.
    if not session_monitoring_enabled(now):return []
    bars=[x for x in bars if x["t"]+M15<=now.timestamp()]
    def boundary(hour):
        return int(dt.datetime.combine(day,dt.time(hour),tzinfo=tz).timestamp())
    start,finish,eu_end=boundary(2),boundary(8),boundary(11)
    asia=[x for x in bars if start<=x["t"]<finish]
    if len(asia)!=(finish-start)//M15 or not asia or asia[0]["t"]!=start or asia[-1]["t"]+M15!=finish:
        return []
    hi=max(x["h"] for x in asia);lo=min(x["l"] for x in asia)
    recent=[]
    for i,b in enumerate(bars):
        if not finish<=b["t"]<eu_end:continue
        for direction,level in (("short",hi),("long",lo)):
            short=direction=="short"
            if not (b["h"]>level>b["c"] if short else b["l"]<level<b["c"]):continue
            pivots=[bars[k] for k in range(1,i-1) if bars[k]["t"]>=finish-3600
                and (bars[k]["l"]<min(bars[k-1]["l"],bars[k+1]["l"]) if short
                     else bars[k]["h"]>max(bars[k-1]["h"],bars[k+1]["h"]))]
            neckline=(pivots[-1]["l"] if short else pivots[-1]["h"]) if pivots else None
            extreme=b["h"] if short else b["l"]
            stage="sweep";event=b;gap=None;shift=None;shiftbar=None
            for k in range(i+1,len(bars)):
                x=bars[k]
                if (x["h"]>extreme if short else x["l"]<extreme):
                    stage=None;break
                if stage=="sweep" and neckline is not None and (x["c"]<neckline if short else x["c"]>neckline):
                    stage="shift";event=x;shift=x["t"]+M15;shiftbar=x
                if stage=="shift" and k>=i+2:
                    a,m=bars[k-2:k]
                    if m["t"]>=shift-M15 and (x["h"]<a["l"] if short else x["l"]>a["h"]):
                        gap=(x["h"],a["l"]) if short else (a["h"],x["l"])
                        stage="fvg";event=x
                # FVG invalidation removes that supplementary zone, not the
                # already observed structural shift. The sweep extreme still invalidates.
                if stage=="fvg" and gap and (x["c"]>gap[1] if short else x["c"]<gap[0]):
                    gap=None;stage="shift";event=shiftbar
            if stage is None:continue
            end=event["t"]+M15
            if not 0<=now.timestamp()-end<M15:continue
            recent.append({"direction":direction,"stage":stage,"event_close":end,"shift_close":shift,
                "head":extreme,"head_open":b["t"],"neckline":neckline,"asia_level":level,
                "fvg":list(gap) if gap else None})
    return recent


def pending_limit_plans(frames, q, close, model, mtf_hits=()):
    """Build a prospective limit from an already confirmed POI, not from a fill.

    FVG/IFVG/OB are alternatives. Keep the existing risk planner and nearest
    verified target. No FVG or already touched limit is never a fabricated fill.
    """
    direction=q["direction"];short=direction=="short";shift=q["shift_close"];head=q["head_open"]
    m15=frames["15m"]["bars"];m5=frames["5m"]["bars"]
    if not 0<=close-shift<2*M15:return []
    last=m5[-1]["c"]
    shiftbar=next((x for x in m15 if x["t"]+M15==shift),None)
    if shiftbar is None:return []
    if any((x["h"]>=q["head"] if short else x["l"]<=q["head"]) for x in m5 if x["t"]>=shift):
        return []
    # Entry POIs must be available before admission. Do not select an arbitrary
    # midpoint or fabricate a POI from the neckline.
    # For IFVG, the original opposing gap can predate the QM head. Its
    # tradable direction becomes available only on the inversion close.
    # Require that inversion belongs to this QM leg and reject any touch
    # after inversion (including before the shift); no retroactive fill.
    local=[("15m",z) for z in prior_poi_zones(m15,M15,close,direction)+ob_zones(m15,M15,close,direction)
           if ((z["kind"]=="IFVG" and head<z["available_at"]<=close)
               or (z["kind"]!="IFVG" and head<=z["formed"] and shift<=z["available_at"]<=close))]
    choices=local+list(mtf_hits)
    out=[]
    for tf,z in choices:
        # First-touched (proximal) edge of the zone; no forced 50% entry.
        entry=z["low"] if short else z["high"]
        if not (entry>last if short else entry<last):continue
        available=z["available_at"] if tf=="15m" and z["kind"]=="IFVG" else max(shift,z["available_at"])
        subsequent=[x for x in m5 if x["t"]>=available]
        if any((x["h"]>=entry if short else x["l"]<=entry) for x in subsequent):continue
        risk=structural_plan(frames,direction,entry,q["head"],z,close,separate_fta=True)
        target=risk.get("take_profit");zone=risk.get("fta_zone")
        if zone and zone["low"]<=shiftbar["c"]<=zone["high"]:
            risk.update(status="withheld",reason="shift_inside_fta")
        elif target is not None and any((x["l"]<=target if short else x["h"]>=target) for x in m5 if x["t"]>=shift):
            risk.update(status="withheld",reason="target_reached_before_order")
        out.append({"direction":direction,"entry_close_utc":close,"htf":tf,
                    "poi_kind":z["kind"],"poi_low":z["low"],"poi_high":z["high"],
                    "poi_formed":z["formed"],"poi_available_at":z["available_at"],
                    **({"fvg_depth":z["fvg_depth"]} if "fvg_depth" in z else {}),
                    "model":model,"entry_mode":"pending_limit_at_confirmed_shift",
                    "shift_close_utc":shift,"neckline":q["neckline"],"qm_head":head,
                    "episode_id":f"{direction}:m15:{shift}",
                    "fvg_optional":True,"venue_candle_close_verified":True,**risk})
    return out


def evaluate(snapshot,now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    out={"status":"unavailable","reasons":[],"shifts":[],"structural_research":[]}
    def fail(reason):
        out["reasons"].append(reason)
        return out
    if not isinstance(snapshot,dict) or snapshot.get("source")!=VENUE or snapshot.get("status")!="verified" or not fresh(snapshot.get("collected_at_utc"),now):
        return fail("stale_or_wrong_venue")
    raw=snapshot.get("timeframes") or {}
    frames={}
    for tf,step in (("5m",300),("15m",900),("1h",3600),("4h",14400)):
        bars=validate_frame(raw.get(tf),step,now)
        if bars is None:return fail("invalid_"+tf)
        frames[tf]={"bars":bars}
    m5=frames["5m"]["bars"]
    close=m5[-1]["t"]+M5
    if not 0<=now.timestamp()-close<=360:return fail("stale_m5")
    for tf,step in (("15m",900),("1h",3600),("4h",14400)):
        if not 0<=close-frames[tf]["bars"][-1]["t"]-step<step:return fail("unaligned_"+tf)
    out["status"]="observed"
    for q in qm_shifts(frames["15m"]["bars"]):
        shift=q["shift_close"]
        if not 0<=close-shift<=LOOKBACK:continue
        short=q["direction"]=="short"
        direction=q["direction"]
        row={**q,"status":"shift_observed","reasons":[]}
        out["shifts"].append(row)
        head=q["head_open"]
        subsequent=[b for b in m5 if shift<=b["t"]]
        if any((b["h"]>=q["head"] if short else b["l"]<=q["head"]) for b in subsequent):
            row["reasons"].append("head_invalidated");continue
        # The POI must exist before the head and be touched during QM formation.
        touch_bars=[b for b in frames["15m"]["bars"] if q["shoulder_open"]<=b["t"]<=head]
        hits=[]
        for tf,step in (("1h",3600),("4h",14400)):
            ht=frames[tf]["bars"]
            for z in prior_poi_zones(ht,step,head,direction)+ob_zones(ht,step,head,direction):
                touch=next((b for b in touch_bars if b["t"]>=z["available_at"] and b["l"]<=z["high"] and b["h"]>=z["low"]),None)
                if touch is None:continue
                if any((b["c"]>z["high"] if short else b["c"]<z["low"]) for b in frames["15m"]["bars"] if touch["t"]<=b["t"]):continue
                if z["kind"]=="FVG":
                    depth=fvg_test_depth(frames,tf,z,head+M15,q["shoulder_open"],close)
                    if not depth["valid"]:
                        row.setdefault("poi_rejections",[]).append({"htf":tf,**z,"fvg_depth":depth})
                        if depth["reason"] not in row["reasons"]:row["reasons"].append(depth["reason"])
                        continue
                    z={**z,"fvg_depth":depth}
                hits.append((tf,z))
        if not hits:row["reasons"].append("no_active_pre_head_mtf_poi");continue
        row["poi_matches"]=[{"htf":tf,**z} for tf,z in hits]
        plans=pending_limit_plans(frames,q,close,"MTF_POI_QM_M15",hits)
        out["structural_research"].extend(plans)
        row["status"]="pending_limit_candidate" if any(p["status"]=="paper_candidate" for p in plans) else "setup_observed"
        if not plans:
            row["reasons"].append("pending_admission_window_elapsed" if close-shift>=2*M15 else "no_unfilled_valid_entry_poi")
        elif row["status"]=="setup_observed":
            row["reasons"].extend(sorted({p.get("reason","risk_withheld") for p in plans}))
    # Session liquidity sweep is a separate structural precursor to a local
    # M15 shift; it does not require the QM head to become a two-right pivot.
    out["session_monitoring"]="enabled_weekday" if session_monitoring_enabled(now) else "disabled_weekend"
    for event in session_sweep_events(frames["15m"]["bars"],now) if session_monitoring_enabled(now) else []:
        out.setdefault("session_events",[]).append(event)
        if event["shift_close"] is None:continue
        plans=pending_limit_plans(frames,event,close,"SESSION_SWEEP_M15_SHIFT")
        out["structural_research"].extend(plans)
    if not out["shifts"] and not any(e.get("shift_close") for e in out.get("session_events",[])):
        out["reasons"].append("no_recent_m15_shift")
    return out
