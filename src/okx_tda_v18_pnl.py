"""#18A/B: frozen two-period TDA detector + #13 lifecycle, offline only."""
import bisect, json, hashlib
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as base
from src.okx_tda_v18 import evaluate, nearest_fta
from src.okx_structural_trailing_research_v1 import advance
from src.okx_entry_evidence_gate_v1 import structural_plan, prior_poi_zones
from src.okx_m15_structural_gate import pending_limit_plans, ob_zones
from src.okx_fvg_width_research_v1 import allowed, prior_poi_zones as width_zones

ROOT=Path("research/tda-v18-pnl-results")
CONTROL=Path("research/structural-stop-trailing-results/365-day-trailing.json")
def digest(bars):
    return hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def fta_at(frames,d,e,close):
    bars=frames["15m"]["bars"]
    opp="short" if d=="long" else "long"
    zones=[]
    for z in prior_poi_zones(bars,900,close,opp)+ob_zones(bars,900,close,opp):
        if z["kind"]=="FVG" and any((b["l"]<=z["low"] if opp=="long" else b["h"]>=z["high"]) for b in bars if b["t"]>=z["available_at"]):
            continue
        zones.append({**z,"tf":"15m","active":True})
    return nearest_fta(zones,d,e,close)

def events(history,idx,start,end):
    out={};reject=Counter();raw=0
    for close in range(start+900,end+1,900):
        s=base.snapshot_at(history,idx,close)
        result=evaluate(s,base.now_at(close))
        reject.update(result["rejections"])
        raw+=len(result["candidates"])
        kept=[]
        for q in result["candidates"]:
            z=q["working_poi"]
            if not allowed(z,base.FRAMES[z["tf"]][1]):
                reject["origin_width"]+=1;continue
            if q["status"]!="research_observed":
                reject["shift_inside_m15_fta"]+=1;continue
            kept.append(q)
        if kept:out[close]=kept
    print("DETECTOR",raw,"raw candidates",len(out),"eligible M15 closes",flush=True)
    return out, reject,raw

def plans(frames,qs,close,mode,reject):
    out=[]
    for q in qs:
        d=q["direction"];z=q["working_poi"];shift=q["shift_close"]
        if mode=="direct":
            if close!=shift:continue
            risk=structural_plan(frames,d,q["shift_price"],q["extreme"],z,close,separate_fta=True)
            proposals=[{**risk,"direction":d,"htf":z["tf"],"poi_kind":"SHIFT","poi_low":z["low"],"poi_high":z["high"],"poi_formed":z["formed"],"poi_available_at":z["available_at"],"entry_mode":"market_next_eligible_open"}]
        else:
            adapted={"direction":d,"shift_close":shift,"head_open":q["touch_at"],"head":q["extreme"],"neckline":q["swing_level"]}
            with patch("src.okx_m15_structural_gate.prior_poi_zones",width_zones):
                proposals=pending_limit_plans(frames,adapted,close,"TDA_MTF_M15_RETEST",())
        for p in proposals:
            if p["status"]!="paper_candidate":
                reject[p.get("reason","risk_withheld")]+=1;continue
            fta=fta_at(frames,d,p["entry"],close)
            if fta and fta["entry_inside"]:
                reject["entry_inside_m15_fta"]+=1;continue
            if mode=="direct":
                p={k:v for k,v in p.items() if k not in ("management","fta","fta_kind","fta_zone")}
            out.append({**p,"model":"TDA_MTF_M15_"+mode.upper(),"entry_close_utc":close,
                "shift_close_utc":shift,"episode_id":f"{d}:m15:{shift}","paper_only":True,
                "origin_poi":z,"shift_evidence":q,"m15_fta_at_entry_plan":fta})
    return out

def market_fill(row,b,rows):
    """Actual next eligible M5 open; frozen stop/target, recheck RR and size."""
    e=b["o"];s=row["stop_loss"];t=row["take_profit"];c=row["cost_bps"];long=row["direction"]=="long"
    cost=e*c/10000;risk=abs(e-s)+cost
    if not (s<e<t if long else t<e<s) or (abs(t-e)-cost)/risk<2:
        return {**row,"status":"cancelled","cancel_reason":"market_open_geometry_or_rr","last_processed":b["t"]}
    equity=1000+sum(x.get("pnl_usd",0) for x in rows[:-1] if x["status"] in ("win","loss","be"))
    qty=min(equity*.01/risk,equity*5/e)
    return {**row,"signal_reference_entry":row["entry"],"entry":e,"quantity_btc":qty,"risk_usd":qty*risk,"status":"open","fill_bar":b["t"]}

def run(history,idx,ev,start,end,mode):
    bars=history["5m"];rows=[];reject=Counter();evaluated=skipped=0;episodes=set()
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    for i in range(lo,hi):
        b=bars[i];close=b["t"]+300;now=base.now_at(close)
        if rows and rows[-1]["status"] in ("pending","open"):
            r=rows[-1]
            if mode=="direct" and r["status"]=="pending" and b["t"]>=r["eligible_from"]:
                if b["t"]!=r["eligible_from"]:raise ValueError("missed market bar")
                r=market_fill(r,b,rows)
            if r["status"] in ("pending","open"):
                r=advance(r,bars[max(0,i-359):i+1],now)
            rows[-1]=r
        if rows and rows[-1]["status"] in ("pending","open"):
            skipped+=1;continue
        if mode=="direct":qs=ev.get(close,[])
        else:
            last=close//900*900
            qs=ev.get(last,[])+ev.get(last-900,[])
        qs=[q for q in qs if 0<=close-q["shift_close"]<1800 and f'{q["direction"]}:m15:{q["shift_close"]}' not in episodes]
        if not qs:continue
        evaluated+=1
        snapshot=base.snapshot_at(history,idx,close);frames=snapshot["timeframes"]
        candidates=plans(frames,qs,close,mode,reject)
        if not candidates:continue
        latest=max(p["shift_close_utc"] for p in candidates)
        candidates=[p for p in candidates if p["shift_close_utc"]==latest]
        if len({p["direction"] for p in candidates})!=1:
            reject["opposing_candidates"]+=1;continue
        p=min(candidates,key=lambda x:(abs(x["take_profit"]-x["entry"]),-abs(x["entry"]-x["stop_loss"]),-x["origin_poi"]["available_at"]))
        preview={"source":base.VENUE,"classification":"paper_signal_preview_only","execution_enabled":False,"generated_at_utc":now.isoformat(),"decision":p["direction"].upper(),"paper_signal":p}
        r=base.admit(preview,rows,now,enabled=True)
        if r:
            episodes.add(p["episode_id"])
            rows.append({**r,**{k:p[k] for k in ("origin_poi","shift_evidence","m15_fta_at_entry_plan")}})
        else:reject["admission_rejected"]+=1
    report=base.report(rows,start,end,"365-day-"+mode,evaluated,skipped,len(episodes),reject)
    report.pop("unique_qm_shifts",None)
    report["scope"]="TDA two-period H1/H4 POI -> M15 local Shift; "+mode+"; #13 structural trailing"
    report["unique_admitted_shift_episodes"]=len(episodes)
    report["by_origin_tf"]={tf:base.stats([r for r in rows if r["origin_poi"]["tf"]==tf]) for tf in ("1h","4h")}
    report["by_origin_kind"]={kind:base.stats([r for r in rows if r["origin_poi"]["kind"]==kind]) for kind in ("FVG","IFVG","OB")}
    report["stop_moves"]=sum(len(r.get("trail_history",[])) for r in rows)
    report["exit_reasons"]=dict(Counter(r.get("exit_reason","unknown") for r in rows if r["status"] in ("win","loss","be")))
    return report

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    assert end-start==365*86400
    control=json.loads(CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,bars in history.items():
        assert digest(bars)==control["history"][tf]["sha256"],"history mismatch "+tf
    idx=base.indexes(history)
    ev,reject,raw=events(history,idx,start,end)
    base.ROOT=ROOT
    results={}
    for mode in ("direct","retest"):
        result=run(history,idx,ev,start,end,mode)
        base.write_result(result,history)
        results[mode]=result
    def compact(r):
        return {k:r[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}
    summary={"history_hash_parity":True,"detector_raw_candidates":raw,"eligible_shift_closes":len(ev),
        "detector_rejections":dict(reject),"control_13":compact(control),
        **{mode:{**compact(r),"by_origin_tf":r["by_origin_tf"],"by_origin_kind":r["by_origin_kind"],"stop_moves":r["stop_moves"],"exit_reasons":r["exit_reasons"]} for mode,r in results.items()},
        "limitations":["two-period only; RB, Key Level, D1 causal context and range detectors absent","299-bar matched control window rather than 600-bar audit","legacy #13 H1/H4 risk geometry and retest pending policy retained; added M15 FTA containment veto, no new proximity threshold","direct fills at first eligible M5 open; conditional RR recheck; fixed 14bps model; funding and historical order flow absent","two separate portfolios, not additive; session-only route absent in new variants"]}
    (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TDA18_COMPARISON",json.dumps(summary,allow_nan=False),flush=True)

if __name__=="__main__":main()
