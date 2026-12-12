"""Single 365-day replay; exact #9 filtered control reused after hash validation."""
import argparse, bisect, json, hashlib
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as base
from src import okx_m15_structural_gate as gate
from src.okx_fvg_width_comparison_research_v1 import attach
from src.okx_independent_liquidity_context_research_v1 import IndependentContextPolicy, MAJOR_MODEL, KEY_MODEL

ROOT=Path("research/key-level-liquidity-results")
CONTROL=Path("research/fvg-width-comparison-results/365-day-extended.json")
ORIGINAL_PENDING=gate.pending_limit_plans
ORIGINAL_STRUCTURAL=base.structural_gate

def run(history,start,end,label,policy):
    idx=base.indexes(history);rows=[];rejections=Counter();seen=set();shifts=set()
    evaluated=skipped=0;bars=history["5m"]
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    if hi-lo!=(end-start)//300:raise ValueError("coverage mismatch")
    def pending(frames,q,close,model,mtf_hits=()):
        plans=ORIGINAL_PENDING(frames,q,close,model,mtf_hits)
        for p in plans:
            if p["htf"]=="15m":
                evidence=policy.local_evidence(p,q)
            else:
                z=next((z for tf,z in mtf_hits if tf==p["htf"] and z["kind"]==p["poi_kind"] and z["formed"]==p["poi_formed"] and z["low"]==p["poi_low"] and z["high"]==p["poi_high"]),None)
                evidence=z.get("formation_evidence") if z is not None else None
            if evidence:
                p["formation_evidence"]=evidence
            else:
                p.update(status="withheld",reason="ordinary_poi_without_causal_context")
        return plans
    def independent_structural(snapshot,now):
        observed=ORIGINAL_STRUCTURAL(snapshot,now)
        if observed["status"]!="observed":return observed
        frames=snapshot["timeframes"]
        close=frames["5m"]["bars"][-1]["t"]+300
        for q in observed["shifts"]:
            if "head_invalidated" in q.get("reasons",[]) or not 0<=close-q["shift_close"]<1800:continue
            ctx=policy.context(q)
            if not ctx:continue
            # No origin POI requirement; only a local limit from the confirmed shift.
            q["independent_context"]=ctx
            for p in pending(frames,q,close,ctx["model"],()):
                p.update(context_type=ctx["context_type"],context_evidence=ctx["evidence"],origin_pois=[])
                observed["structural_research"].append(p)
        return observed
    # Patch only candidate construction; opposing risk uses original raw geometry.
    with patch.object(gate,"prior_poi_zones",policy.origin_gaps),patch.object(gate,"ob_zones",policy.origin_obs),patch.object(gate,"pending_limit_plans",pending),patch.object(base,"structural_gate",independent_structural):
        for i in range(lo,hi):
            close=bars[i]["t"]+300;now=base.now_at(close)
            if rows and rows[-1]["status"] in ("pending","open"):
                rows[-1]=base.advance(rows[-1],bars[max(0,i-359):i+1],now)
            if rows and rows[-1]["status"] in ("pending","open"):
                skipped+=1;continue
            # D1 is context for provenance only; frozen production snapshot still 4 TFs.
            snapshot=base.snapshot_at({tf:history[tf] for tf in base.FRAMES},idx,close)
            preview,observed=base.structural_preview(snapshot,close)
            p=preview.get("paper_signal")
            evaluated+=1
            for q in observed["shifts"]:shifts.add((q["direction"],q["shift_close"]))
            for plan in observed["structural_research"]:
                key=(plan.get("episode_id"),plan.get("htf"),plan.get("poi_kind"),plan.get("poi_formed"))
                if key not in seen:
                    seen.add(key)
                    if plan.get("status")!="paper_candidate":rejections[plan.get("reason","unknown")]+=1
            row=base.admit(preview,rows,now,enabled=True)
            if row:
                if not p.get("formation_evidence"):raise ValueError("admitted missing formation evidence")
                row=attach(row,p,observed)
                row["formation_evidence"]=p["formation_evidence"]
                if p.get("model") in (MAJOR_MODEL,KEY_MODEL):
                    row.update(context_type=p["context_type"],context_evidence=p["context_evidence"])
                    if row["origin_pois"]:raise ValueError("independent model incorrectly requires POI")
                if any(not z.get("formation_evidence") for z in row["origin_pois"]):raise ValueError("admitted unqualified origin")
                rows.append(row)
            if (i-lo)%2880==0:print(label,i-lo,"/",hi-lo,len(rows),flush=True)
    result=base.report(rows,start,end,label,evaluated,skipped,len(shifts),rejections)
    result["scope"]="research #12 independent key-level and major-liquidity context added to #11; #9 widths and lifecycle"
    result["rules"]={"ordinary_origin":"confirmed swing close and prior sweep or qualified higher POI contact; K-level PD/PW/PM sweep proxy",
        "local":"same confirmed shift displacement or independently qualified formation; IFVG unchanged",
        "higher":"strictly higher TF, recursive ordinary POI qualification; D1 available; no W1/MN zones",
        "independent_models":[MAJOR_MODEL,KEY_MODEL],"independent_origin_poi_required":False,"major_liquidity_proxy":"confirmed unswept H1/H4 swing or prior D/W/M extreme; head wick sweep and reclaim","key_level_proxy":"prior D/W/M extreme touch or rejection; separately labeled","risk_geometry":"unchanged","historical_order_flow":False,"minimum_width_usd":{"15m":30,"1h":100}}
    for key in ("entry_poi_tf","poi_kind"):
        result["by_"+key]={str(v):base.stats([x for x in rows if x.get(key)==v]) for v in set(x.get(key) for x in rows)}
    groups=defaultdict(list)
    for x in rows:groups[x["entry_poi_tf"]+"/"+x["poi_kind"]].append(x)
    result["by_entry_tf_kind"]={k:base.stats(v) for k,v in sorted(groups.items())}
    return result

def digest(bars):
    return hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    end=base.utc_date(base.END);start=base.utc_date(base.START if args.mode=="full" else "2026-12-07")
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    # Independent D1 context, preserve original four-TF frozen snapshot.
    base.FRAMES["1d"]=("1Dutc",86400)
    try:history["1d"]=base.download("1d",start,end)
    finally:base.FRAMES.pop("1d")
    control=json.loads(CONTROL.read_text())
    if args.mode=="full":
        assert control["start_utc"]==base.dt.datetime.fromtimestamp(start,base.dt.timezone.utc).isoformat()
        assert control["end_exclusive_utc"]==base.dt.datetime.fromtimestamp(end,base.dt.timezone.utc).isoformat()
        for tf in base.FRAMES:
            if digest(history[tf])!=control["history"][tf]["sha256"]:raise ValueError("control history mismatch "+tf)
    label="365-day-context" if args.mode=="full" else "smoke-3d"
    result=run(history,start,end,label,IndependentContextPolicy(history))
    base.ROOT=ROOT;base.write_result(result,history)
    if args.mode=="full":
        def compact(d):
            return {k:d[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}
        summary={"control_source":"research/fvg-width-comparison-results/365-day-extended.json","control_run":48955150100,"four_tf_history_hash_parity":True,"control":compact(control),"context":compact(result),"context_by_entry_tf_kind":result["by_entry_tf_kind"],"context_by_model":result["by_model"]}
        (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
        print("CONTEXT_COMPARISON",json.dumps(summary),flush=True)
if __name__=="__main__":main()
