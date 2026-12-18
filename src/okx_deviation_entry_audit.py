"""Research-only continuation of the five historical deviation examples.
No new recognition, selection, outcome labels, signals or live writes.
"""
import json
from collections import Counter
from pathlib import Path
from src.okx_structural_risk_v3 import plan

S=900
STEPS={"15m":S,"1h":3600,"4h":14400,"1d":86400}
WATCH="CONSERVATIVE_RECLAIM_WAIT_RETEST"
READY={WATCH,"AGGRESSIVE_POI_PROXY","CONSERVATIVE_RETEST_PROXY"}

def assess_zone(event, zone, m15, *, btc=False):
    """Explain a prospective, not yet touched, proximal-edge limit.
    The input route is a recognition proxy; geometry never validates it.
    No future bars, market-entry substitutions, or outcome-based labels.
    """
    at=event["at"]; b=event["bounds"]; e=event["episode"]; q=event["shift"]
    route=event["route"]["route"]; long=e["direction"]=="long"
    lo,hi=b["low"],b["high"]; edge=lo if long else hi
    target=hi if long else lo
    reasons=[]
    out={"route":route,"zone":zone,"decision_at":at,"range":[lo,hi],
         "range_tf":event["range_tf"],"direction":e["direction"],
         "shift_tf":q["tf"],"shift_close":q["shift_close"],
         "sweep_extreme":e["extreme"],"target_boundary_hypothesis":target,
         "trade_allowed":False,"reasons":reasons}
    if route not in READY:
        reasons.append("route_not_ready");return out
    if not b["confirmed_at"]<=e["sweep_open"]<=e["extreme_open"]<q["shift_close"]<=at or q["direction"]!=e["direction"]:
        reasons.append("invalid_chronology");return out
    if not (e["extreme"]<lo if long else e["extreme"]>hi):
        reasons.append("no_external_sweep");return out
    if q["tf"]=="15m" and at-q["shift_close"]>=2*S:
        reasons.append("pending_admission_window_elapsed")
    if route=="AGGRESSIVE_POI_PROXY" and not event.get("external_poi_candidates"):
        reasons.append("external_poi_missing");return out
    if route=="AGGRESSIVE_POI_PROXY" and e.get("reclaim_close") is not None:
        reasons.append("aggressive_route_already_reclaimed");return out
    if route==WATCH:
        out["requires_future_retest"]=True
        if not (e.get("reclaim_close") and e["extreme_open"]<e["reclaim_close"]<=at
                and event["route"].get("retest_close") is None):
            reasons.append("reclaim_missing_or_retest_already_seen");return out
    if route=="CONSERVATIVE_RETEST_PROXY" and not (
        e.get("reclaim_close") is not None and
        max(e["reclaim_close"],q["shift_close"])<(event["route"].get("retest_close") or 0)<=at):
        reasons.append("reclaim_retest_not_confirmed");return out
    zlo,zhi=zone["low"],zone["high"]
    avail=zone["available_at"];kind=zone["kind"]
    if not 0<zlo<zhi or zone.get("direction")!=e["direction"] or not e["extreme_open"]<avail<=at:
        reasons.append("invalid_zone_chronology_or_direction");return out
    if kind!="IFVG" and not (e["extreme_open"]<=zone["formed"] and q["shift_close"]<=avail):
        reasons.append("zone_not_from_shift_leg");return out
    if btc and kind in ("FVG","IFVG") and zhi-zlo < {"15m":30,"1h":100}[q["tf"]]:
        reasons.append("btc_minimum_fvg_width")
    entry=zhi if long else zlo
    out["entry"]=entry
    if route in (WATCH,"CONSERVATIVE_RETEST_PROXY") and not lo<entry<hi:
        reasons.append("conservative_entry_outside")
    if route=="AGGRESSIVE_POI_PROXY" and not (entry<edge if long else entry>edge):
        reasons.append("aggressive_entry_not_outside")
    # Use only already closed M15 bars. Confirm continuous history from the
    # shift leg; a historical touch before admission is not a new order.
    start=e["extreme_open"]
    seq=[x for x in m15 if start<=x["t"] and x["t"]+S<=at]
    if [x["t"] for x in seq]!=list(range(start,at,S)) or not seq:
        reasons.append("history_unverified");return out
    last=seq[-1]["c"];out["decision_close_price"]=last
    if route==WATCH and not lo<last<hi:reasons.append("decision_outside_range")
    if not (entry<last if long else entry>last):
        reasons.append("limit_not_on_retest_side")
    if any((x["l"]<=entry if long else x["h"]>=entry) for x in seq if x["t"]>=avail):
        reasons.append("limit_already_touched")
    if any((x["l"]<e["extreme"] if long else x["h"]>e["extreme"]) for x in seq):
        reasons.append("episode_extreme_invalidated")
    if any((x["h"]>=target if long else x["l"]<=target) for x in seq if x["t"]>=q["shift_close"]):
        reasons.append("boundary_target_already_reached")
    anchor=min(e["extreme"],zlo) if long else max(e["extreme"],zhi)
    # Reuse frozen risk formula: 3bps structural buffer, 14bps round trip.
    # Opposite range boundary is a hypothesis, not verified untouched liquidity.
    if not (anchor<entry<target if long else target<entry<anchor):
        reasons.append("invalid_risk_geometry");return out
    risk=plan(e["direction"],entry,anchor,[],[target],cost_bps=14,buffer_bps=3)
    out.update(stop=risk["stop_loss"],rr_net_to_boundary=risk["rr_net_estimate"])
    if risk["rr_net_estimate"]<2:
        reasons.append("net_rr_below_two")
    out["geometry_status"]="rejected" if reasons else "candidate_geometry_only"
    if route==WATCH and not reasons:out["geometry_status"]="watch_only"
    return out

def apply_fta(row,snapshot):
    row["fta_at_shift"]=snapshot
    if snapshot.get("at")!=row["shift_close"] or not snapshot.get("opposing"):
        row["reasons"].append("shift_fta_unknown")
    elif any(z and z["inside"] and z["available_at"]<=row["shift_close"]
             for z in snapshot["opposing"].values()):
        row["reasons"].append("shift_inside_fta")
    if row["blocking_fta_observed"]:
        row["reasons"].append("limit_inside_fta")
    if row["reasons"]:row["geometry_status"]="blocked"

def audit_case(result, rows, *, providers=None, fta=None, aggregate=None):
    if providers is None:
        from src.okx_entry_evidence_gate_v1 import prior_poi_zones
        from src.okx_m15_structural_gate import ob_zones
        providers=(prior_poi_zones,ob_zones)
    if fta is None or aggregate is None:
        from src.okx_deviation_case_replay import fta_context, aggregate as agg
        fta=fta or fta_context;aggregate=aggregate or agg
    frames={"15m":rows,**{tf:aggregate(rows,step) for tf,step in STEPS.items() if tf!="15m"}}
    by_open={b["t"]:b for b in rows}; counts=Counter(); findings=[]; seen=set();cache={}
    for ev in result["route_events"]:
        route=ev["route"]["route"]
        if route not in READY:
            counts["route_not_ready"]+=1;continue
        q=ev["shift"];e=ev["episode"];at=ev["at"];tf=q["tf"];step=STEPS[tf]
        sweep=by_open.get(e["extreme_open"])
        frame_bar=next((x for x in frames[tf] if x["t"]+step==q["shift_close"]),None)
        if not sweep or not frame_bar or sweep["l" if e["direction"]=="long" else "h"]!=e["extreme"] or frame_bar["c"]!=q["shift_price"]:
            counts["historical_anchor_mismatch"]+=1;continue
        prefix=[x for x in frames[tf] if x["t"]+step<=at]
        zones=[z for p in providers for z in p(prefix,step,at,e["direction"]) if e["extreme_open"]<z["available_at"]<=at]
        if not zones:counts["no_local_zone"]+=1
        for z in zones:
            key=(at,ev["range_tf"],ev["bounds"]["low"],ev["bounds"]["high"],
                 e["direction"],e["extreme_open"],q["tf"],q["shift_close"],route,
                 z["kind"],z["low"],z["high"],z["available_at"])
            if key in seen:continue
            seen.add(key)
            a=assess_zone(ev,z,rows,btc=result["case"]["symbol"]=="BTC-USDT-SWAP")
            for reason in a["reasons"]:counts[reason]+=1
            if a.get("geometry_status") in ("watch_only","candidate_geometry_only"):
                fkey=(e["direction"],a["entry"],a["target_boundary_hypothesis"],at)
                if fkey not in cache:
                    cache[fkey]=fta(frames,STEPS,*fkey)
                a["fta_at_proposed_limit"]=cache[fkey]
                a["blocking_fta_observed"]=any(v and v.get("inside") for v in cache[fkey]["opposing"].values())
                skey=(e["direction"],q["shift_price"],a["target_boundary_hypothesis"],q["shift_close"])
                if skey not in cache:
                    cache[skey]=fta(frames,STEPS,*skey)
                apply_fta(a,cache[skey])
                if a["geometry_status"]=="blocked":
                    counts.update(a["reasons"])
                    findings.append(a)
                    continue
                counts["watch_only" if route==WATCH else "geometry_candidate_only"]+=1
                if a["blocking_fta_observed"]:counts["entry_inside_opposing_proxy"]+=1
            findings.append(a)
    return dict(case=result["case"]["name"],counts=dict(counts),findings=findings,
                recognition_source_run=49322828154,raw_history_hash_parity="not_proven",
                status="NOT_VALIDATED",trade_allowed=False,
                missing=["range selection and retirement","independent Shift validation","RB/Breaker FTA coverage","unswept target verification","M5 execution parity","same-venue expert annotations"])

def main():
    from src.okx_deviation_case_replay import fetch,ts,DAY
    root=Path("previous-deviation-results")
    out=Path("research/deviation-validation/entry-audit");out.mkdir(parents=True,exist_ok=True)
    total=[]
    for p in sorted(root.rglob("*.json")):
        result=json.loads(p.read_text())
        if not isinstance(result,dict) or "route_events" not in result:continue
        case=result["case"]
        rows=fetch(case["symbol"],ts(case["start"])-60*DAY,ts(case["end"]))
        report=audit_case(result,rows);total.append({"case":report["case"],"counts":report["counts"],"status":report["status"]})
        if case["symbol"]=="BTC-USDT-SWAP":
            print("BTC_WATCH",json.dumps(sorted(set((r["shift_close"],r["entry"],r["blocking_fta_observed"]) for r in report["findings"] if r.get("geometry_status")=="watch_only" and r["direction"]=="long"))),flush=True)
        (out/p.name).write_text(json.dumps(report,indent=2,allow_nan=False))
        print("ENTRY_AUDIT",json.dumps(total[-1]),flush=True)
    if len(total)!=5:raise ValueError("Expected five prior case artifacts")
    (out/"summary.json").write_text(json.dumps(total,indent=2))

if __name__=="__main__":main()
