"""Causal TDA v18 research primitives. Not live trade admission."""
from __future__ import annotations

def local_shift(bars, step, touch_index, direction):
    """Nearest confirmed opposite swing BEFORE touch; first body close beyond.
    One-left/right pivot is a research proxy. No shoulder sweep/QM requirement.
    Returns None if the touch extreme is exceeded before confirmation.
    """
    if direction not in ("long", "short") or not 2 <= touch_index < len(bars):
        return None
    long = direction == "long"
    field = "h" if long else "l"
    pivots = []
    for i in range(1, touch_index-1):
        a,b,c = bars[i-1:i+2]
        if (b[field] > max(a[field],c[field]) if long else b[field] < min(a[field],c[field])):
            pivots.append(b)
    if not pivots:
        return None
    swing = pivots[-1]
    touch = bars[touch_index]
    level = swing[field]
    extreme = touch["l" if long else "h"]
    if (touch["c"] > level if long else touch["c"] < level):
        # OHLC alone does not establish intra-candle touch→break order.
        return None
    for b in bars[touch_index+1:]:
        if (b["l"] < extreme if long else b["h"] > extreme):
            return None
        if (b["c"] > level if long else b["c"] < level):
            return {"direction":direction,"touch_at":touch["t"],"swing_at":swing["t"],
                    "swing_level":level,"extreme":extreme,"shift_close":b["t"]+step,
                    "shift_price":b["c"],"pivot_rule":"one_left_right_research"}
    return None

def nearest_fta(zones, direction, entry, at):
    """Opposing active subordinate POI only. Caller verifies TF and status."""
    long = direction == "long"
    eligible=[]
    for z in zones:
        if (z.get("direction")==direction or z.get("kind") not in ("FVG","OB","RB")
            or z.get("available_at",at+1)>at or z.get("active") is not True):
            continue
        lo,hi=z["low"],z["high"]
        if lo<=entry<=hi:
            distance=0
        elif long and lo>entry:
            distance=lo-entry
        elif not long and hi<entry:
            distance=entry-hi
        else:
            continue
        eligible.append((distance,z))
    if not eligible:return None
    distance,z=min(eligible,key=lambda x:x[0])
    return {**z,"distance":distance,"entry_inside":distance==0}

def deviation_setup(bars,step,range_low,range_high,confirmed_at,direction):
    """Confirmed/frozen range supplied by independent range detector.
    No midpoint entry; no cancellation merely because of an outside close.
    Require an outside extreme then an inside CLOSE and confirmed Shift.
    """
    if not range_low<range_high or direction not in ("long","short"):
        return None
    long=direction=="long"
    idx=None
    for i,b in enumerate(bars):
        if b["t"]<confirmed_at:continue
        outside=b["l"]<range_low if long else b["h"]>range_high
        if outside:
            if idx is None or (b["l"]<bars[idx]["l"] if long else b["h"]>bars[idx]["h"]):
                idx=i
        if idx is None or i<=idx or not range_low<=b["c"]<=range_high:continue
        shift=local_shift(bars[:i+1],step,idx,direction)
        if shift is None or shift["shift_close"]!=b["t"]+step:continue
        return {**shift,"range_low":range_low,"range_high":range_high,
                "take_profit":range_high if long else range_low,
                "stop_anchor":shift["extreme"],"return_close":b["t"]+step}
    return None

def evaluate(snapshot,now):
    """Independent two-period diagnostic. Does not create paper/live signals.
    Existing verified venue candles and zone detectors; M15 only.
    D1→H4 and range detectors are not yet integrated.
    """
    from src.okx_market_context_v1 import validate_frame
    from src.okx_entry_evidence_gate_v1 import prior_poi_zones, fresh, VENUE, fvg_test_depth
    from src.okx_m15_structural_gate import ob_zones
    out={"classification":"tda_v18_shadow_only","primary_ltf":"15m","m5_confirmation_required":False,
         "trade_signal":None,"candidates":[],"rejections":[]}
    if not isinstance(snapshot,dict) or snapshot.get("source")!=VENUE or snapshot.get("status")!="verified" or not fresh(snapshot.get("collected_at_utc"),now):
        out["rejections"].append("unverified_snapshot");return out
    raw=snapshot.get("timeframes") or {}
    frames={}
    for tf,step in (("5m",300),("15m",900),("1h",3600),("4h",14400)):
        b=validate_frame(raw.get(tf),step,now)
        if b is None:
            out["rejections"].append("invalid_"+tf);return out
        frames[tf]={"bars":b}
    bars=frames["15m"]["bars"]
    close=bars[-1]["t"]+900
    if not 0<=now.timestamp()-close<900:
        out["rejections"].append("stale_m15");return out
    for i in range(max(2,len(bars)-13),len(bars)-1):
        touch=bars[i]
        for direction in ("long","short"):
            shift=local_shift(bars,900,i,direction)
            if not shift or shift["shift_close"]!=close:continue
            for tf,step in (("1h",3600),("4h",14400)):
                ht=frames[tf]["bars"]
                for z in prior_poi_zones(ht,step,touch["t"],direction)+ob_zones(ht,step,touch["t"],direction):
                    if not touch["l"]<=z["high"] or not touch["h"]>=z["low"]:continue
                    if any((b["c"]<z["low"] if direction=="long" else b["c"]>z["high"]) for b in bars[i:]):continue
                    if z["kind"]=="FVG":
                        depth=fvg_test_depth(frames,tf,z,touch["t"]+900,touch["t"],close)
                        if not depth["valid"]:
                            out["rejections"].append(depth["reason"]);continue
                    else:depth=None
                    opp="short" if direction=="long" else "long"
                    fta_zones=[]
                    for f in prior_poi_zones(bars,900,close,opp)+ob_zones(bars,900,close,opp):
                        if f["kind"]=="FVG" and any((b["l"]<=f["low"] if opp=="long" else b["h"]>=f["high"]) for b in bars if b["t"]>=f["available_at"]):continue
                        fta_zones.append({**f,"tf":"15m","active":True})
                    fta=nearest_fta(fta_zones,direction,shift["shift_price"],close)
                    out["candidates"].append({**shift,"model":"MTF_POI_M15_LOCAL_SHIFT",
                        "working_poi":{**z,"tf":tf,"role":"context_not_entry","depth":depth},
                        "entry_model":"shift_close_reference_not_fill","fta":fta,
                        "status":"withheld" if fta and fta["entry_inside"] else "research_observed",
                        "limitations":["RB_not_implemented","FTA_proximity_not_calibrated","no_verified_TP_RR_or_fill","three_period_context_not_integrated"]})
    return out
