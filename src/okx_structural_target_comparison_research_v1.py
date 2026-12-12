"""Three fresh portfolios: #9 width control, nearest MTF target, adaptive target."""
import argparse
import bisect
from collections import Counter
import json
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_fvg_width_research_v1 as width
from unittest.mock import patch
from src import okx_structural_target_research_v1 as target

ROOT=Path("research/structural-target-comparison-results")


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

def run(history,start,end,label,mode):
    idx=base.indexes(history);rows=[];rejections=Counter();seen=set();shifts=set()
    evaluated=skipped=0;bars=history["5m"]
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    if hi-lo!=(end-start)//300:raise ValueError("coverage mismatch")
    for i in range(lo,hi):
        close=bars[i]["t"]+300;now=base.now_at(close)
        if rows and rows[-1]["status"] in ("pending","open"):
            rows[-1]=target.advance(rows[-1],bars[max(0,i-359):i+1],now) if mode=="adaptive" else base.advance(rows[-1],bars[max(0,i-359):i+1],now)
        if rows and rows[-1]["status"] in ("pending","open"):
            skipped+=1;continue
        snapshot=base.snapshot_at(history,idx,close)
        with patch("src.okx_m15_structural_gate.prior_poi_zones",width.prior_poi_zones):
            if mode=="control":
                preview,observed=base.structural_preview(snapshot,close)
            else:
                with patch("src.okx_m15_structural_gate.pending_limit_plans",target.pending_plans):
                    preview,observed=base.structural_preview(snapshot,close)
        p=preview.get("paper_signal");plans=[]
        evaluated+=1
        for q in observed["shifts"]:shifts.add((q["direction"],q["shift_close"]))
        for plan in plans+observed["structural_research"]:
            key=(plan.get("episode_id"),plan.get("htf"),plan.get("poi_kind"),plan.get("poi_formed"))
            if key not in seen:
                seen.add(key)
                if plan.get("status")!="paper_candidate":rejections[plan.get("reason","unknown")]+=1
        row=base.admit(preview,rows,now,enabled=True)
        if row:
            row=attach(row,p,observed)
            if mode!="control":row=target.attach(row,p,mode=="adaptive")
            rows.append(row)
        if (i-lo)%2880==0:print(label,i-lo,"/",hi-lo,len(rows),flush=True)
    result=base.report(rows,start,end,label,evaluated,skipped,len(shifts),rejections)
    result["session_weekend_policy"]="disabled_Warsaw_weekends"
    result["scope"]="width_filtered_"+mode
    result["filter_definition"]={"minimum_width_usd":{"15m":30,"1h":100},"origin_and_entry":True,
        "nearest_MTF_target":mode!="control","adaptive_virtual_checkpoint":mode=="adaptive",
        "minimum_initial_net_RR":2,"session_model_unchanged":True,"historical_order_flow":False}
    result["exit_reasons"]=dict(Counter(x.get("exit_reason","production_exit") for x in rows if x["status"] in ("win","loss","be")))
    result["extended_orders"]=sum(x.get("extension_count",0)>0 for x in rows)
    result["realized_win_R_buckets"]={name:sum(x["status"]=="win" and lo<=x["r_multiple"]<hi for x in rows)
        for name,lo,hi in (("under_1.5",0,1.5),("1.5_to_2",1.5,2),("2_to_3",2,3),("3_to_5",3,5),("5_or_more",5,float("inf")))}
    for field in ("entry_poi_tf","shift_tf"):
        result["by_"+field]={str(v):base.stats([x for x in rows if x.get(field)==v]) for v in set(x.get(field) for x in rows)}
    combos=sorted({(x["model"],x["entry_poi_tf"],x["poi_kind"]) for x in rows})
    result["by_model_entry_tf_kind"]={"/".join(k):base.stats([x for x in rows if (x["model"],x["entry_poi_tf"],x["poi_kind"])==k]) for k in combos}
    result["by_origin_tf_set"]={"+".join(k) or "session_or_unknown":base.stats([x for x in rows if tuple(x["origin_poi_tfs"])==k]) for k in sorted({tuple(x["origin_poi_tfs"]) for x in rows})}
    return result

def pair(history,start,end,label):
    results={mode:run(history,start,end,label+"-"+mode,mode) for mode in ("control","nearest","adaptive")}
    base.ROOT=ROOT
    for mode,result in results.items():
        for x in result["journal"]:
            if x["model"]=="SESSION_SWEEP_M15_SHIFT" and base.dt.datetime.fromisoformat(x["issued_at_utc"]).astimezone(__import__("zoneinfo").ZoneInfo("Europe/Warsaw")).weekday()>=5:
                raise ValueError("weekend session admitted")
            if not width.allowed({"kind":x["poi_kind"],"low":x["entry_poi_low"],"high":x["entry_poi_high"]},base.FRAMES[x["entry_poi_tf"]][1]):
                raise ValueError("undersized entry admitted")
            if any(not width.allowed(z,base.FRAMES[z["timeframe"]][1]) for z in x["origin_pois"]):
                raise ValueError("undersized origin admitted")
            if mode!="control" and x["model"]=="MTF_POI_QM_M15":
                if x["initial_tp"]!=x["target_candidates"][0]["price"] or x["initial_net_rr"]<2:
                    raise ValueError("invalid initial target")
        base.write_result(result,history)
    keys=("stats","orders","profit_factor_usd","expectancy_r","closed_equity_drawdown_pct","max_loss_streak","extended_orders","realized_win_R_buckets","exit_reasons","by_model","by_entry_poi")
    summary={"period":label,"versions":{mode:{key:r[key] for key in keys} for mode,r in results.items()}}
    (ROOT/(label+"-comparison.json")).write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TARGET_COMPARISON",json.dumps(summary),flush=True)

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
