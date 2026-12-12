"""Frozen #13 lifecycle; separate #19 two-period direct/retest and three-period retest."""
import bisect,json
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from src import okx_tda_v18_pnl as old
from src import okx_tda_v19 as new
from src import okx_live_parity_replay_v1 as base

ROOT=Path("research/tda-v19-results")
ORIGINAL_SNAPSHOT=base.snapshot_at
ORIGINAL_PLANS=old.plans
ORIGINAL_MARKET=old.market_fill

def snapshot_factory(daily):
    idx=[x["t"] for x in daily]
    def snap(history,index,close):
        s=ORIGINAL_SNAPSHOT(history,index,close)
        end=bisect.bisect_right(idx,close-86400)
        s["timeframes"]["1d"]={"status":"ok","bars":daily[max(0,end-60):end]}
        return s
    return snap

def fta_at(frames,d,e,close):
    return new.nearest(new.barriers(frames,d,close),d,e,close,"15m")

def plans(frames,qs,close,mode,reject):
    # Old planner retains fixed target and original lifecycle. Gate full
    # barrier chain separately; do not silently change #13 manager.
    with patch.object(old,"fta_at",fta_at):
        candidates=ORIGINAL_PLANS(frames,qs,close,mode,reject)
    cache={};out=[]
    for p in candidates:
        d=p["direction"]
        if d not in cache:cache[d]=new.barriers(frames,d,close)
        zones=cache[d]
        ok,z=new.barrier_gate(zones,d,p["entry"],p["stop_loss"],p["take_profit"],close)
        if not ok:
            reject["close_or_inside_barrier_"+z["tf"]]+=1;continue
        p["shift_evidence"]={**p["shift_evidence"],"barriers_at_plan":zones,"nearest_barrier":z,
            "fta_min_gross_r_experimental":new.MIN_FTA_R}
        p["m15_fta_at_entry_plan"]=new.nearest(zones,d,p["entry"],close,"15m")
        p["model"]="TDA19_"+mode.upper()
        out.append(p)
    return out

def market_fill(row,b,rows):
    # Revalidate on actual next eligible M5 open; don't use its future OHLC.
    ok,z=new.barrier_gate(row["shift_evidence"]["barriers_at_plan"],row["direction"],
        b["o"],row["stop_loss"],row["take_profit"],b["t"])
    if not ok:
        return {**row,"status":"cancelled","cancel_reason":"actual_market_open_close_to_barrier","last_processed":b["t"]}
    return ORIGINAL_MARKET(row,b,rows)

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    assert end-start==365*86400
    control=json.loads(old.CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,bars in history.items():
        assert old.digest(bars)==control["history"][tf]["sha256"],"history mismatch "+tf
    idx=base.indexes(history);daily=new.daily_bars(history["4h"])
    assert len(daily)>=365 and all(b["t"]-a["t"]==86400 for a,b in zip(daily,daily[1:]))
    base.ROOT=ROOT
    summaries={}
    def compact(r):
        return {k:r[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}
    with patch.object(base,"snapshot_at",snapshot_factory(daily)),patch.object(old,"plans",plans),patch.object(old,"market_fill",market_fill):
        for strict,modes in ((False,("direct","retest")),(True,("retest",))):
            with patch.object(old,"evaluate",lambda s,n:new.evaluate(s,n,strict=strict)):
                ev,reject,raw=old.events(history,idx,start,end)
            for mode in modes:
                name=("three-period-" if strict else "two-period-")+mode
                result=old.run(history,idx,ev,start,end,mode)
                result["label"]="365-day-"+name
                result["scope"]="TDA19 "+name+"; frozen #13 trailing; gross 1R active-barrier research gate"
                result["detector_rejections"]=dict(reject)
                result["detector_raw_candidates"]=raw
                result["eligible_shift_closes"]=len(ev)
                base.write_result(result,history)
                summaries[name]={**compact(result),"by_origin_tf":result["by_origin_tf"],
                    "by_origin_kind":result["by_origin_kind"],"stop_moves":result["stop_moves"],
                    "exit_reasons":result["exit_reasons"],"detector_raw_candidates":raw,
                    "eligible_shift_closes":len(ev),"detector_rejections":dict(reject),
                    "plan_rejections":result["rejections_unique_proposals_first_observed"]}
    summary={"history_hash_parity":True,"control_13":compact(control),"variants":summaries,
        "limitations":["1R gross proximity, 2/2 pivots, 3-bar OB leg, 18 H4 context bars are research assumptions, not course thresholds",
        "IFVG depth after inversion treated like FVG as experiment; M15 entry OB retains legacy definition after validated context",
        "D1 derived from same H4 data with ~49d warmup; daily barriers use up to 60 prior days; strict model requires D1 event and H4 Shift then H4 origin and M15 Shift",
        "RB, range/deviation, full two-period Key Level route and session-only route not implemented; no historical funding/order flow",
        "FTA gate evaluated at decision/market open; pending order lifecycle unchanged, no new dynamic M15 barrier check at retest fill",
        "no production changes; separate portfolios; aggregate effects, not individual causal attribution"]}
    (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TDA19_COMPARISON",json.dumps(summary,allow_nan=False),flush=True)

if __name__=="__main__":main()
