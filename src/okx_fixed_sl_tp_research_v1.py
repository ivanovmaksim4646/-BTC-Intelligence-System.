"""Research #15: fixed initial stop and fixed target; no open-position management."""
from src.forward_paper_journal_v1 import advance as original_advance
from src.okx_outcome_tracker_v1 import check_bar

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
        s=r["stop_loss"]
        stop=b["l"]<=s if long else b["h"]>=s
        target=b["h"]>=p if long else b["l"]<=p
        if stop and target:return {**r,"status":"censored_same_bar"}
        if stop or target:
            price=(min(s,b["o"]) if long else max(s,b["o"])) if stop else p
            pnl=r["quantity_btc"]*((price-e)*(1 if long else -1)-e*r["cost_bps"]/10000)
            # BE denotes nominal entry fill; cost is still counted.
            status="win" if pnl>0 else "be" if pnl==0 else "loss"
            reason="fixed_tp" if target else "initial_sl"
            return {**r,"status":status,"exit_price":price,"closed_at":t+300,
                    "pnl_usd":pnl,"r_multiple":pnl/r["risk_usd"],"exit_reason":reason}
    return r
