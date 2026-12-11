"""Research-only ordinary FVG entry filter. IFVG/OB and risk context unchanged."""
from src.okx_entry_evidence_gate_v1 import confirmed_pivots
from src.okx_live_parity_replay_v1 import now_at, signal_gate

STEPS={"15m":900,"1h":3600,"4h":14400}
SWEEP_LOOKBACK_BEFORE_FIRST=2

def sweep_evidence(bars,step,plan,close):
    """Same-TF confirmed unswept pivot -> reclaim -> FVG displacement.
    First or middle FVG candle, or up to two candles before the first,
    may perform the sweep. Only closed data through gap confirmation.
    """
    direction=plan.get("direction");formed=plan.get("poi_formed")
    if direction not in ("long","short") or type(formed) is not int:return None
    if plan.get("poi_available_at")!=formed+step or formed+step>close:return None
    bars=[b for b in bars if b["t"]+step<=formed+step]
    if len(bars)<7 or bars[-1]["t"]!=formed:return None
    if any(v["t"]-u["t"]!=step for u,v in zip(bars,bars[1:])):return None
    i=len(bars)-1
    a,b,c=bars[-3:];short=direction=="short"
    # Confirm the precise gap, not just a time label, and require the
    # displacement candle to close through the first candle's extreme.
    if short:
        if not (c["h"]<a["l"] and b["c"]<min(b["o"],a["l"])):return None
        if plan.get("poi_low")!=c["h"] or plan.get("poi_high")!=a["l"]:return None
    else:
        if not (c["l"]>a["h"] and b["c"]>max(b["o"],a["h"])):return None
        if plan.get("poi_low")!=a["h"] or plan.get("poi_high")!=c["l"]:return None
    pivots=confirmed_pivots(bars,step,"long" if short else "short",formed+step)
    # A two-right pivot must already have been confirmed at sweep OPEN.
    # A prior wick through that level consumes it, even if it later reclaims.
    key="h" if short else "l"
    for j in range(i-1,max(-1,i-3-SWEEP_LOOKBACK_BEFORE_FIRST),-1):
        s=bars[j]
        if any((x[key]>s[key] if short else x[key]<s[key]) for x in bars[j+1:]):continue
        for p in reversed(pivots):
            level=p["level"]
            if p["confirmed_at"]>s["t"]:continue
            if not (s["h"]>level>s["c"] if short else s["l"]<level<s["c"]):continue
            if any((x[key]>=level if short else x[key]<=level)
                   for x in bars[:j] if x["t"]>=p["pivot_at"]+step):continue
            return {"pivot_open":p["pivot_at"],"pivot_confirmed_at":p["confirmed_at"],
                    "liquidity_level":level,"sweep_open":s["t"],"sweep_close":s["t"]+step,
                    "sweep_extreme":s[key],"displacement_open":b["t"],
                    "fvg_confirmed_at":formed+step,"direction":direction}
    return None

def filter_plans(plans,snapshot,close):
    allowed=[];rejected=[]
    for p in plans:
        if p.get("poi_kind")!="FVG" or p.get("status")!="paper_candidate":
            allowed.append(p);continue
        tf=p.get("htf")
        step=STEPS.get(tf)
        evidence=sweep_evidence(snapshot["timeframes"][tf]["bars"],step,p,close) if step else None
        if evidence is not None:
            allowed.append({**p,"fvg_sweep_evidence":{"tf":tf,**evidence}})
        else:
            withheld={**p,"status":"withheld","reason":"fvg_without_formation_sweep"}
            allowed.append(withheld);rejected.append(withheld)
    return allowed,rejected

def selected(preview,observed,snapshot,close,rows,extended):
    if not extended:return preview,preview.get("paper_signal"),[]
    plans,rejected=filter_plans(observed["structural_research"],snapshot,close)
    # Use original signal gate and ranking, with only ordinary FVG entry
    # eligibility changed. Opposing FVG in SL/FTA/TP and origin context stay.
    now=now_at(close)
    missing=["macro","breadth","liquidation_heatmap","reconciled_flow_4h","historical_spot_futures_flow","historical_oi","historical_funding","historical_tradingview"]
    confluence={"source":preview["source"],"classification":"okx_confluence_research_only","generated_at_utc":now.isoformat(),
        "m5_close_s":close,"missing":missing,"conflicts":[],"watch_direction":None}
    gate={"source":preview["source"],"classification":"independently_reconstructed_okx_paper_hypotheses",
        "generated_at_utc":now.isoformat(),"diagnostics":{"latest_m5_close_s":close},
        "m15_structural_gate":{k:v for k,v in observed.items() if k!="structural_research"},
        "structural_research":plans,"reasons":observed["reasons"]}
    out=signal_gate(confluence,gate,now)
    return out,out.get("paper_signal"),rejected
