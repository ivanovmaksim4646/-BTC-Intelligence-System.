"""Research only: MTF-origin nearest structural target and adaptive checkpoints.

Keep original admission RR >= 2, stop anchor, width filter, weekend policy.
A runner uses a virtual checkpoint, NOT a limit that is moved after filling.
Only completed candles authorize changes effective on the next M5 bar.
"""
from unittest.mock import patch
from src.okx_structural_risk_v3 import plan as production_plan
from src.okx_m15_structural_gate import pending_limit_plans as production_pending
from src.forward_paper_journal_v1 import advance as production_advance
from src.okx_market_context_v1 import fresh_structure_break
from src.okx_entry_evidence_gate_v1 import confirmed_pivots
from src.okx_outcome_tracker_v1 import check_bar

def structural_targets(direction,entry,zones,liquidity):
    long=direction=="long"
    targets={}
    for z in zones:
        if z["direction"]==direction:continue
        edge=z["low"] if long else z["high"]
        if not (edge>entry if long else edge<entry):continue
        distal=z["high"] if long else z["low"]
        old=targets.get(edge)
        if old is None or (distal>old["acceptance"] if long else distal<old["acceptance"]):
            targets[edge]={"price":edge,"kind":"opposing_"+z["kind"],"acceptance":distal,
                           "zone":{"low":z["low"],"high":z["high"],"kind":z["kind"]}}
    for level in liquidity:
        if level>entry if long else level<entry:
            targets.setdefault(level,{"price":level,"kind":"unswept_liquidity","acceptance":level,"zone":None})
    return sorted(targets.values(),key=lambda x:abs(x["price"]-entry))

def nearest_plan(direction,entry,head,zones,liquidity,*,cost_bps=14,buffer_bps=3,separate_fta=False):
    r=production_plan(direction,entry,head,zones,liquidity,cost_bps=cost_bps,
                      buffer_bps=buffer_bps,separate_fta=False)
    if "take_profit" not in r:return r
    targets=structural_targets(direction,entry,zones,liquidity)
    if not targets or targets[0]["price"]!=r["take_profit"]:raise ValueError("nearest target mismatch")
    t=targets[0]
    return {**r,"fta":t["price"],"fta_kind":t["kind"],"fta_zone":t["zone"],
            "target_kind":t["kind"],"management":"fta_or_ltf_shift_be_v1",
            "structural_targets":targets}

def pending_plans(frames,q,close,model,mtf_hits=()):
    if model!="MTF_POI_QM_M15":return production_pending(frames,q,close,model,mtf_hits)
    with patch("src.okx_entry_evidence_gate_v1.plan",nearest_plan):
        return production_pending(frames,q,close,model,mtf_hits)

def attach(row,p,adaptive):
    targets=p.get("structural_targets")
    if p.get("model")!="MTF_POI_QM_M15" or not targets:return row
    return {**row,"initial_tp":p["take_profit"],"initial_net_rr":p["rr_net_estimate"],
            "target_candidates":targets,"target_index":0,"target_policy":"adaptive" if adaptive else "nearest_static",
            "checkpoint_history":[],"extension_count":0}

def aggregate_m15(bars):
    out=[]
    for i in range(len(bars)-2):
        a,b,c=bars[i:i+3]
        if a["t"]%900 or b["t"]!=a["t"]+300 or c["t"]!=a["t"]+600:continue
        out.append({"t":a["t"],"o":a["o"],"h":max(x["h"] for x in (a,b,c)),
                    "l":min(x["l"] for x in (a,b,c)),"c":c["c"]})
    return out

def settle(r,price,t,reason):
    long=r["direction"]=="long"
    pnl=r["quantity_btc"]*((price-r["entry"])*(1 if long else -1)-r["entry"]*r["cost_bps"]/10000)
    status="be" if r.get("be_trigger") and price==r["entry"] else ("win" if pnl>0 else "loss")
    return {**r,"status":status,"exit_price":price,"closed_at":t,"pnl_usd":pnl,
            "r_multiple":pnl/r["risk_usd"],"exit_reason":reason}

def next_target(r,close):
    long=r["direction"]=="long"
    extreme=r["favorable_extreme"]
    targets=r["target_candidates"]
    for i in range(r["target_index"]+1,len(targets)):
        z=targets[i]
        touched=extreme>=z["price"] if long else extreme<=z["price"]
        if touched:
            # Never jump a touched opposing zone that has not been accepted.
            if not (close>z["acceptance"] if long else close<z["acceptance"]):return None
            continue
        if z["price"]>close if long else z["price"]<close:return i
    return None

def advance(row,bars,now):
    if row.get("target_policy")!="adaptive" or row["status"]!="open":
        return production_advance(row,bars,now)
    # Replay caller invokes once per M5 close. Refuse missing/ambiguous intervals.
    fresh=[(i,b) for i,b in enumerate(bars) if b["t"]>row["last_processed"] and b["t"]+300<=now.timestamp()]
    if not fresh:return row
    if len(fresh)!=1:raise ValueError("adaptive replay must advance one closed M5 bar at a time")
    i,b=fresh[0];r=dict(row);t=b["t"]
    if not check_bar(b):raise ValueError("invalid bar")
    if t!=r["last_processed"]+300:return {**r,"status":"censored_gap"}
    r["last_processed"]=t
    long=r["direction"]=="long";e=r["entry"];s=r.get("active_stop_loss",r["stop_loss"])
    if r.get("exit_next_open"):
        return settle(r,b["o"],t,r["exit_next_open"])
    if b["l"]<=s if long else b["h"]>=s:
        return settle(r,min(s,b["o"]) if long else max(s,b["o"]),t+300,"structural_stop")
    p=r["take_profit"]
    extreme=b["h"] if long else b["l"]
    prior=r.get("favorable_extreme",e)
    r["favorable_extreme"]=max(prior,extreme) if long else min(prior,extreme)
    if (extreme>=p if long else extreme<=p) and "checkpoint_touched" not in r:
        r["checkpoint_touched"]=t
        r["checkpoint_history"]=[*r["checkpoint_history"],{"target":p,"touch_bar":t,"kind":r["target_candidates"][r["target_index"]]["kind"]}]
    # Counterarguments are closed-candle evidence, not an absence of data.
    m5_event=fresh_structure_break(bars[:i+1],"5m")
    opp="bearish" if long else "bullish";same="bullish" if long else "bearish"
    if "checkpoint_touched" in r and m5_event and m5_event["kind"].startswith(opp):
        r["exit_next_open"]="opposing_m5_after_checkpoint";return r
    if (t+300)%900:return r
    m15=aggregate_m15(bars[:i+1])
    event=fresh_structure_break(m15,"15m") if len(m15)>=12 else None
    net_now=(b["c"]-e)*(1 if long else -1)-e*r["cost_bps"]/10000
    if event and event["kind"].startswith(opp) and (net_now>0 or "checkpoint_touched" in r):
        r["exit_next_open"]="opposing_m15_profit_exit";return r
    if "checkpoint_touched" not in r:return r
    z=r["target_candidates"][r["target_index"]]
    accepted=(b["c"]>z["acceptance"] if long else b["c"]<z["acceptance"])
    # Extend only with a fresh same-side M15 body break, accepted target and
    # another previously verified, still-unswept objective. No arbitrary 5R TP.
    nxt=next_target(r,b["c"]) if accepted and event and event["kind"].startswith(same) else None
    if nxt is None:
        r["exit_next_open"]="checkpoint_no_confirmed_continuation";return r
    r["target_index"]=nxt;r["take_profit"]=r["target_candidates"][nxt]["price"]
    r["extension_count"]+=1;r.pop("checkpoint_touched",None)
    r["checkpoint_history"][-1]={**r["checkpoint_history"][-1],"accepted_close":t+300,"next_target":r["take_profit"]}
    # Tighten only behind a confirmed post-fill M15 swing, effective next bar.
    pivots=[x for x in confirmed_pivots(m15,900,"short" if long else "long",t+300)
            if x["pivot_at"]>=r["fill_bar"]]
    if pivots:
        level=pivots[-1]["level"]*(.9997 if long else 1.0003)
        if s<level<b["c"] if long else b["c"]<level<s:
            r["active_stop_loss"]=level
            r["stop_trailing_effective_from"]=t+300
    return r
