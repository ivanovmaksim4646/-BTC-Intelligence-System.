"""Fresh paired comparison of baseline versus formation-sweep-only ordinary FVG entries."""
import argparse
import bisect
from collections import Counter
import json
import hashlib
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_fvg_sweep_filter_research_v1 as sweep

ROOT=Path("research/fvg-sweep-comparison-results")
selected=sweep.selected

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
      "origin_pois":origin,"origin_poi_tfs":sorted({z["timeframe"] for z in origin}),
      **({"fvg_sweep_evidence":p["fvg_sweep_evidence"]} if "fvg_sweep_evidence" in p else {})}

def run(history,start,end,label,extended):
    idx=base.indexes(history);rows=[];rejections=Counter();seen=set();shifts=set();filter_rejected=set()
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
        filter_rejected.update((p["episode_id"],p["htf"],p["poi_formed"]) for p in plans)
        for q in observed["shifts"]:shifts.add((q["direction"],q["shift_close"]))
        for plan in plans+observed["structural_research"]:
            key=(plan.get("episode_id"),plan.get("htf"),plan.get("poi_kind"),plan.get("poi_formed"))
            if key not in seen:
                seen.add(key)
                if plan.get("status")!="paper_candidate":rejections[plan.get("reason","unknown")]+=1
        row=base.admit(preview,rows,now,enabled=True)
        if row:rows.append(attach(row,p,observed))
        if (i-lo)%2880==0:print(label,i-lo,"/",hi-lo,len(rows),flush=True)
    result=base.report(rows,start,end,label,evaluated,skipped,len(shifts),rejections)
    result["unique_sweep_rejected_proposals"]=len(filter_rejected)
    result["scope"]="baseline_with_ordinary_FVG_entry_formation_sweep_filter" if extended else "unchanged_frozen_M15_baseline"
    result["filter_definition"]={"ordinary_FVG_entry_only":True,"same_tf_sweep":True,"pivot_right_bars":2,
        "max_bars_before_first_fvg_candle":sweep.SWEEP_LOOKBACK_BEFORE_FIRST,"wick_sweep_and_close_reclaim":True,
        "middle_candle_directional_close_break_first_candle":True,"origin_and_risk_context_unchanged":True}
    result["selection_policy"]="unchanged ranking after FVG eligibility filter" if extended else "unchanged"
    for field in ("entry_poi_tf","shift_tf"):
        result["by_"+field]={str(v):base.stats([x for x in rows if x.get(field)==v]) for v in set(x.get(field) for x in rows)}
    combos=sorted({(x["model"],x["entry_poi_tf"],x["poi_kind"]) for x in rows})
    result["by_model_entry_tf_kind"]={"/".join(k):base.stats([x for x in rows if (x["model"],x["entry_poi_tf"],x["poi_kind"])==k]) for k in combos}
    result["by_origin_tf_set"]={"+".join(k) or "session_or_unknown":base.stats([x for x in rows if tuple(x["origin_poi_tfs"])==k]) for k in sorted({tuple(x["origin_poi_tfs"]) for x in rows})}
    return result

def pair(history,start,end,label):
    original=run(history,start,end,label+"-baseline",False)
    expanded=run(history,start,end,label+"-extended",True)
    prior_path=Path("research/h1-m5-comparison-results")/(label+"-baseline.json")
    prior=json.loads(prior_path.read_text())
    for tf,bars in history.items():
        digest=hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()
        if digest!=prior["history"][tf]["sha256"]:raise ValueError("history parity failure: "+tf)
    if original["journal"]!=prior["journal"]:raise ValueError("baseline journal parity failure")
    for key in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r"):
        if original[key]!=prior[key]:raise ValueError("baseline parity failure: "+key)
    for result in (original,expanded):
        result["baseline_parity_verified"]=True
    if any(x.get("poi_kind")=="FVG" and not x.get("fvg_sweep_evidence") for x in expanded["journal"]):
        raise ValueError("filtered replay admitted FVG without sweep evidence")
    base.ROOT=ROOT
    for result in (original,expanded):base.write_result(result,history)
    # Compare independently generated portfolios, not additive attribution.
    a,b=original["stats"],expanded["stats"]
    diff={k:b[k]-a[k] for k in ("pnl_usd","pnl_pct","total_r","wins","losses","be","cancelled","censored")}
    diff["closed_equity_drawdown_pct"]=expanded["closed_equity_drawdown_pct"]-original["closed_equity_drawdown_pct"]
    diff["orders"]=expanded["orders"]-original["orders"]
    new=expanded["by_entry_poi"].get("FVG",{})
    summary={"period":label,"baseline":a,"extended":b,"delta":diff,"filtered_FVG_attribution":new,"baseline_FVG_attribution":original["by_entry_poi"].get("FVG",{}),"rejected_FVG_proposals":expanded["unique_sweep_rejected_proposals"],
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
