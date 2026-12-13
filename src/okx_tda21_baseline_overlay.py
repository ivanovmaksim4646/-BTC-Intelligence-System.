"""#21: preserve #13 admission, test supplemental TDA20 candidates separately.
Research only. Pivot corroboration is an experimental proxy, not a course rule.
"""
import bisect
import json
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as base
from src import okx_tda20_pnl as tda
from src import okx_tda20_recognition as rec
from src import okx_tda_v18_pnl as replay
from src.okx_fvg_width_comparison_research_v1 import attach, run as baseline_run
from src import okx_fvg_width_research_v1 as width
from src.okx_structural_trailing_research_v1 import advance

ROOT=Path("research/tda21-results")
CONTROL=replay.CONTROL

def qualified(q, policy):
    # #13 already includes its own session route; do not duplicate it here.
    if q.get("pivot_proxy")=="legacy_session" or q.get("working_poi",{}).get("tf")=="SESSION":
        return False
    if policy=="all":return True
    if policy=="corroborated":
        return q.get("pivot_proxy")==2 or q.get("pivot_1_2_agree") is True
    raise ValueError(policy)

def select_supplemental(candidates):
    if not candidates:return None
    newest=max(p["shift_close_utc"] for p in candidates)
    candidates=[p for p in candidates if p["shift_close_utc"]==newest]
    if len({p["direction"] for p in candidates})!=1:return None
    # Freeze #20 supplemental ranking across A/B; do not alter #13 ranking.
    return min(candidates,key=lambda x:(abs(x["take_profit"]-x["entry"]),
        -abs(x["entry"]-x["stop_loss"]),-x["origin_poi"]["available_at"]))

def run_overlay(history,idx,events,start,end,policy):
    bars=history["5m"]; rows=[]; rejects=Counter(); used=set(); observed_shifts=set()
    evaluated=skipped=0; opportunities=Counter()
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    assert hi-lo==(end-start)//300
    for i in range(lo,hi):
        close=bars[i]["t"]+300;now=base.now_at(close)
        if rows and rows[-1]["status"] in ("pending","open"):
            rows[-1]=advance(rows[-1],bars[max(0,i-359):i+1],now)
        if rows and rows[-1]["status"] in ("pending","open"):
            skipped+=1;continue
        snap=base.snapshot_at(history,idx,close)
        with patch("src.okx_m15_structural_gate.prior_poi_zones",width.prior_poi_zones):
            preview,obs=base.structural_preview(snap,close)
        evaluated+=1
        for q in obs["shifts"]:observed_shifts.add((q["direction"],q["shift_close"]))
        p=preview.get("paper_signal")
        if p:
            opportunities["baseline_preview"]+=1
            row=base.admit(preview,rows,now,enabled=True)
            if row:
                rows.append({**attach(row,p,obs),"admission_source":"baseline13"})
                if row.get("episode_id"):used.add(row["episode_id"])
                opportunities["baseline_admitted"]+=1
            # Never substitute a supplemental signal for an existing #13 preview,
            # even if the common admission layer rejects that preview.
            continue
        last=close//900*900
        qs=[q for q in events.get(last,[])+events.get(last-900,[])
            if 0<=close-q["shift_close"]<1800
            and f'{q["direction"]}:m15:{q["shift_close"]}' not in used
            and qualified(q,policy)]
        if not qs:continue
        opportunities["supplemental_evaluations"]+=1
        p=select_supplemental(tda.plans(snap["timeframes"],qs,close,"retest",rejects))
        if not p:continue
        extra_preview={"source":base.VENUE,"classification":"paper_signal_preview_only",
            "execution_enabled":False,"generated_at_utc":now.isoformat(),
            "decision":p["direction"].upper(),"paper_signal":p}
        row=base.admit(extra_preview,rows,now,enabled=True)
        if row:
            used.add(p["episode_id"])
            rows.append({**row,**{k:p[k] for k in ("origin_poi","shift_evidence","m15_fta_at_entry_plan")},
                "admission_source":"supplemental20"})
            opportunities["supplemental_admitted"]+=1
        else:rejects["admission_rejected"]+=1
    result=base.report(rows,start,end,"365-day-tda21-"+policy,evaluated,skipped,len(observed_shifts),rejects)
    result["scope"]="Frozen #13 first; supplemental TDA20 retest only when no #13 preview; "+policy
    result["opportunities"]=dict(opportunities)
    result["by_admission_source"]=tda.groups(rows,lambda r:r["admission_source"])
    result["by_session_time"]=tda.groups(rows,lambda r:tda.time_group(r["shift_close_utc"]))
    result["baseline_orders_displaced_or_changed"]=None
    return result

def key(row):return (row["direction"],row["shift_close_utc"])
def compare_control(actual,expected):
    # Preserve exact parity. Diagnostics are persisted before failing, never
    # substitute stored #13 outcomes for a freshly reproduced control.
    fields=("id","status","direction","entry","stop_loss","take_profit","r_multiple",
            "risk_usd","quantity_btc","pnl_usd","fill_bar","closed_at","exit_reason",
            "active_stop_loss","trail_history")
    av,ev=actual["stats"],expected["stats"]
    differences={k:{"actual":av.get(k),"expected":ev.get(k)}
                 for k in sorted(set(av)|set(ev)) if av.get(k)!=ev.get(k)}
    aj,ej=actual["journal"],expected["journal"]
    first=None
    for i,(a,e) in enumerate(zip(aj,ej)):
        diff={k:{"actual":a.get(k),"expected":e.get(k)} for k in fields if a.get(k)!=e.get(k)}
        if diff:
            first={"index":i,"actual_id":a.get("id"),"expected_id":e.get("id"),"fields":diff}
            break
    diagnostic={"python":__import__("sys").version,"stats_differences":differences,
                "actual_orders":len(aj),"expected_orders":len(ej),"first_journal_mismatch":first}
    ROOT.mkdir(parents=True,exist_ok=True)
    (ROOT/"control-parity-diagnostic.json").write_text(json.dumps(diagnostic,indent=2,allow_nan=False)+"\n")
    print("TDA21_CONTROL_DIAGNOSTIC",json.dumps(diagnostic,allow_nan=False),flush=True)
    assert not differences,"control stats changed"
    assert len(aj)==len(ej) and first is None,"control journal changed"

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    assert end-start==365*86400
    expected=json.loads(CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,bars in history.items():assert replay.digest(bars)==expected["history"][tf]["sha256"],tf
    idx=base.indexes(history)
    with patch.object(base,"advance",advance):
        control=baseline_run(history,start,end,"365-day-tda21-control",True)
    ROOT.mkdir(parents=True,exist_ok=True)
    base.ROOT=ROOT
    base.write_result(control,history)
    compare_control(control,expected)
    print("TDA21_CONTROL_PARITY_OK",flush=True)
    rec.main()
    events=defaultdict(list);seen=set()
    for line in (rec.ROOT/"events.jsonl").open():
        for q in tda.convert(json.loads(line)):
            z=q["working_poi"]
            k=(q["direction"],q["shift_close"],q["touch_at"],z["tf"],z["kind"],z["low"],z["high"],z["available_at"])
            if k not in seen:
                seen.add(k);events[q["shift_close"]].append(q)
    assert events
    ROOT.mkdir(parents=True,exist_ok=True);base.ROOT=ROOT
    base.write_result(control,history)
    results={}
    closed=lambda r:[x for x in r["journal"] if x["status"] in ("win","loss","be")]
    control_keys={key(x) for x in closed(control)}
    for policy in ("all","corroborated"):
        r=run_overlay(history,idx,events,start,end,policy)
        kept={key(x) for x in closed(r) if x["admission_source"]=="baseline13"}
        r["baseline_orders_displaced_or_changed"]=len(control_keys-kept)
        r["baseline_closed_shift_overlap"]=len(control_keys&kept)
        base.write_result(r,history)
        results[policy]={**tda.compact(r),"by_admission_source":r["by_admission_source"],
            "opportunities":r["opportunities"],"baseline_orders_displaced_or_changed":r["baseline_orders_displaced_or_changed"],
            "baseline_closed_shift_overlap":r["baseline_closed_shift_overlap"]}
    summary={"history_hash_parity":True,"reproduced_control_journal":True,"control_13":tda.compact(control),
        "variants":results,"limitations":[
        "No production changes; same 365-day development sample, not out-of-sample validation.",
        "Supplemental TDA20 only when no #13 preview. A supplemental order can still occupy the single active slot and displace later #13 orders.",
        "The corroboration proxy is an experiment, not a user/course requirement. TDA20 detector still selects k1 before k2; nonmatching k2 events are not reconstructed here.",
        "Supplemental IFVG repeat/OB origin uncertainty and legacy planner/ranking remain unchanged; this experiment isolates baseline priority and pivot corroboration rather than claiming to fix all theory.",
        "No historical order flow/funding/liquidation map; original screenshots not recovered."]}
    (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TDA21_COMPARISON",json.dumps(summary,allow_nan=False),flush=True)

if __name__=="__main__":main()
