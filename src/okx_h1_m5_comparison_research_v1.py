"""Fresh paired comparison: frozen baseline versus baseline + H1/M5.
Read only candle inputs. Each portfolio starts empty, no historical trades reused.
"""
import argparse
import bisect
from collections import Counter
import json
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_h1_m5_continuation_research_v1 as extra

ROOT=Path("research/h1-m5-comparison-results")
def selected(preview,observed,snapshot,close,rows,extended):
    p=preview.get("paper_signal")
    if p and not (extended and extra.duplicate_cross_model(p,rows)):
        return preview,p,[]
    if not extended:return preview,p,[]
    plans=extra.evaluate(snapshot,close)
    plans=[p for p in plans if not extra.duplicate_cross_model(p,rows)]
    p=extra.choose(plans)
    if p is None:return {**preview,"decision":"NO_TRADE","paper_signal":None},None,plans
    return {**preview,"decision":p["direction"].upper(),"paper_signal":{**p,"paper_only":True,"risk_fraction_cap":.01,"leverage_cap":5}},p,plans

def attach(row,p,observed):
    if not p:return row
    origin=p.get("origin_pois")
    if origin is None:
        origin=[]
        for q in observed.get("shifts",[]):
            if q["direction"]==p["direction"] and q["shift_close"]==p["shift_close_utc"]:
                origin=[{**z,"timeframe":z["htf"]} for z in q.get("poi_matches",[])]
                break
    return {**row,"entry_poi_tf":p.get("htf"),"entry_poi_formed":p.get("poi_formed"),
      "entry_poi_low":p.get("poi_low"),"entry_poi_high":p.get("poi_high"),
      "shift_tf":p.get("shift_tf","15m"),"correction_head_open":p.get("qm_head"),
      "origin_pois":origin,"origin_poi_tfs":sorted({z["timeframe"] for z in origin})}

def run(history,start,end,label,extended):
    idx=base.indexes(history);rows=[];rejections=Counter();seen=set();shifts=set()
    evaluated=skipped=0;bars=history["5m"]
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    if hi-lo!=(end-start)//300:raise ValueError("coverage mismatch")
    for i in range(lo,hi):
        close=bars[i]["t"]+300;now=base.now_at(close)
        if rows and rows[-1]["status"] in ("pending","open"):
            rows[-1]=base.advance(rows[-1],bars[max(0,i-359):i+1],now)
        if rows and rows[-1]["status"] in ("pending","open"):
            skipped+=1;continue
        snapshot=base.snapshot_at(history,idx,close)
        preview,observed=base.structural_preview(snapshot,close)
        preview,p,plans=selected(preview,observed,snapshot,close,rows,extended)
        evaluated+=1
        for q in observed["shifts"]:shifts.add((q["direction"],q["shift_close"]))
        for plan in observed["structural_research"]+plans:
            key=(plan.get("episode_id"),plan.get("htf"),plan.get("poi_kind"),plan.get("poi_formed"))
            if key not in seen:
                seen.add(key)
                if plan.get("status")!="paper_candidate":rejections[plan.get("reason","unknown")]+=1
        row=base.admit(preview,rows,now,enabled=True)
        if row:rows.append(attach(row,p,observed))
        if (i-lo)%2880==0:print(label,i-lo,"/",hi-lo,len(rows),flush=True)
    result=base.report(rows,start,end,label,evaluated,skipped,len(shifts),rejections)
    result["scope"]="baseline_plus_H1_POI_M5_SHIFT" if extended else "unchanged_frozen_M15_baseline"
    result["new_model_thresholds"]={"body_multiple":extra.IMPULSE_BODY_MULTIPLE,"body_median_lookback_h1":20,
        "break_prior_h1_extremes":3,"close_near_impulse_extreme_fraction":.25,"poi_max_age_hours":48,
        "m5_pivot_right_bars":2,"m5_correction_lookback_bars":extra.CORRECTION_WINDOW}
    result["selection_policy"]="baseline first, M5 fallback; one active; cross-model same-side same M15 head candle dedup" if extended else "unchanged"
    for field in ("entry_poi_tf","shift_tf"):
        result["by_"+field]={str(v):base.stats([x for x in rows if x.get(field)==v]) for v in set(x.get(field) for x in rows)}
    combos=sorted({(x["model"],x["entry_poi_tf"],x["poi_kind"]) for x in rows})
    result["by_model_entry_tf_kind"]={"/".join(k):base.stats([x for x in rows if (x["model"],x["entry_poi_tf"],x["poi_kind"])==k]) for k in combos}
    result["by_origin_tf_set"]={"+".join(k) or "session_or_unknown":base.stats([x for x in rows if tuple(x["origin_poi_tfs"])==k]) for k in sorted({tuple(x["origin_poi_tfs"]) for x in rows})}
    return result

def pair(history,start,end,label):
    original=run(history,start,end,label+"-baseline",False)
    expanded=run(history,start,end,label+"-extended",True)
    base.ROOT=ROOT
    for result in (original,expanded):base.write_result(result,history)
    # Compare independently generated portfolios, not additive attribution.
    a,b=original["stats"],expanded["stats"]
    diff={k:b[k]-a[k] for k in ("pnl_usd","pnl_pct","total_r","wins","losses","be","cancelled","censored")}
    diff["closed_equity_drawdown_pct"]=expanded["closed_equity_drawdown_pct"]-original["closed_equity_drawdown_pct"]
    diff["orders"]=expanded["orders"]-original["orders"]
    new=expanded["by_model"].get(extra.MODEL,{})
    summary={"period":label,"baseline":a,"extended":b,"delta":diff,"new_model_attribution":new,
      "baseline_profit_factor":original["profit_factor_usd"],"extended_profit_factor":expanded["profit_factor_usd"],
      "baseline_expectancy":original["expectancy_r"],"extended_expectancy":expanded["expectancy_r"],
      "baseline_drawdown_pct":original["closed_equity_drawdown_pct"],"extended_drawdown_pct":expanded["closed_equity_drawdown_pct"]}
    (ROOT/(label+"-comparison.json")).write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("PAIRED_COMPARISON",json.dumps(summary),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    end=base.utc_date(base.END);start=base.utc_date(base.START if args.mode=="full" else "2026-12-07")
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    if args.mode=="smoke":pair(history,start,end,"smoke-3d")
    else:
        pair(history,base.utc_date(base.HALF_START),end,"six-month")
        pair(history,start,end,"365-day")

if __name__=="__main__":main()
