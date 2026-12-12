"""#14: one-time adverse M15 shift defense; fixed TP, no market exit."""
from src.forward_paper_journal_v1 import advance as original_advance, opposing_shift
from src.okx_entry_evidence_gate_v1 import confirmed_pivots
from src.okx_outcome_tracker_v1 import check_bar

BUFFER_BPS=3

def aggregate_m15(bars):
    out=[]
    for i in range(len(bars)-2):
        a,b,c=bars[i:i+3]
        if a["t"]%900 or b["t"]!=a["t"]+300 or c["t"]!=a["t"]+600:continue
        out.append(dict(t=a["t"],o=a["o"],h=max(x["h"] for x in (a,b,c)),
                        l=min(x["l"] for x in (a,b,c)),c=c["c"]))
    return out

def continuation(bars,direction,fill_bar,previous_level=None):
    """Body close beyond a confirmed impulse swing; protect the intervening
    confirmed correction swing. Both pivots must follow the actual fill.
    Do not require a separate external BOS trend classification.
    """
    if len(bars)<7:return None
    long=direction=="long"
    last=bars[-1];previous=bars[-2];at=last["t"]
    # Pivots must already be confirmed at the break candle OPEN.
    highs=confirmed_pivots(bars,900,"long",at)
    lows=confirmed_pivots(bars,900,"short",at)
    swings=highs if long else lows
    corrections=lows if long else highs
    eligible=[p for p in swings if p["pivot_at"]>=fill_bar+300]
    if not eligible:return None
    # The latest structural high/low is the level that matters; no picking
    # a distant convenient swing after the latest has already been broken.
    p=eligible[-1];level=p["level"]
    if previous_level is not None and not (level>previous_level if long else level<previous_level):return None
    if not (previous["c"]<=level<last["c"] if long else previous["c"]>=level>last["c"]):return None
    if any((b["c"]>level if long else b["c"]<level) for b in bars[:-1] if b["t"]>p["pivot_at"]):return None
    retests=[q for q in corrections if q["pivot_at"]>p["pivot_at"] and q["pivot_at"]>=fill_bar+300]
    if not retests:return None
    q=retests[-1]
    # The correction must still be intact through the confirming candle.
    if any((b["l"]<=q["level"] if long else b["h"]>=q["level"]) for b in bars if b["t"]>q["pivot_at"]):return None
    return dict(break_level=level,broken_swing_open=p["pivot_at"],protected_level=q["level"],
                protected_swing_open=q["pivot_at"],confirmed_close=at+900)

MAX_MICRO_LOSS_R=0.20
BE_TOLERANCE_R=1e-8

def defensive_level(row, bars, price, active_stop):
    """Select the closest net-to-zero buffered confirmed pivot, not nearest in time.
    No stop is invented when no structural candidate is executable.
    """
    long=row["direction"]=="long"
    e=row["entry"]; q=row["quantity_btc"]; risk=row["risk_usd"]
    if q<=0 or risk<=0 or not bars:return None
    fee=e*row["cost_bps"]/10000
    candidates=[]
    for p in confirmed_pivots(bars,900,"short" if long else "long",bars[-1]["t"]+900):
        if p["pivot_at"]<row["fill_bar"]+300:continue
        level=p["level"]*(1-BUFFER_BPS/10000 if long else 1+BUFFER_BPS/10000)
        if not (active_stop<level<price if long else price<level<active_stop):continue
        net=q*((level-e)*(1 if long else -1)-fee)/risk
        if -MAX_MICRO_LOSS_R<=net<=BE_TOLERANCE_R:
            candidates.append((net,p["pivot_at"],level))
    if not candidates:return None
    net,pivot,level=max(candidates)
    return dict(protected_swing_open=pivot,new_stop=level,planned_net_r=net)

def advance(row,bars,now):
    if row["status"]!="open":
        return original_advance(row,bars,now)
    r=dict(row)
    for i,b in enumerate(bars):
        if not check_bar(b):raise ValueError("invalid bar")
        t=b["t"]
        if t<=r["last_processed"] or t+300>now.timestamp():continue
        if t!=r["last_processed"]+300:return {**r,"status":"censored_gap"}
        r["last_processed"]=t
        long=r["direction"]=="long";e=r["entry"];p=r["take_profit"]
        s=r.get("active_stop_loss",r["stop_loss"])
        stop=b["l"]<=s if long else b["h"]>=s
        target=b["h"]>=p if long else b["l"]<=p
        if stop and target:return {**r,"status":"censored_same_bar"}
        if stop or target:
            price=(min(s,b["o"]) if long else max(s,b["o"])) if stop else p
            pnl=r["quantity_btc"]*((price-e)*(1 if long else -1)-e*r["cost_bps"]/10000)
            # BE denotes nominal entry fill; cost is still counted.
            status="be" if abs(pnl/r["risk_usd"])<=BE_TOLERANCE_R else "win" if pnl>0 else "loss"
            reason="fixed_tp" if target else "defensive_sl" if r.get("trail_history") else "initial_sl"
            return {**r,"status":status,"exit_price":price,"closed_at":t+300,
                    "pnl_usd":pnl,"r_multiple":pnl/r["risk_usd"],"exit_reason":reason}
        if r.get("trail_history") or (t+300)%900:continue
        recent=bars[max(0,i-359):i+1]
        if any(v["t"]-u["t"]!=300 for u,v in zip(recent,recent[1:])):continue
        if not opposing_shift(bars,i,r["fill_bar"],r["direction"],"15m"):continue
        event=defensive_level(r,aggregate_m15(recent),b["c"],s)
        if event is None:continue
        r["active_stop_loss"]=event["new_stop"]
        r["trail_history"]=[{**event,"old_stop":s,"effective_from":t+300,"confirmed_close":t+300,
                             "trigger":"opposing_m15_shift"}]
    return r
