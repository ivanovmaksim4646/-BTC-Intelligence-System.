"""Fail-closed paper signal admission; no real orders or inferred probabilities."""
import datetime as dt
import json
import math
from pathlib import Path
from src.okx_confluence_v2 import fresh, VENUE
DATA=Path("data")
def evaluate(confluence, gate, now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    out={"generated_at_utc":now.isoformat(),"source":VENUE,"classification":"paper_signal_preview_only",
         "decision":"NO_TRADE","paper_signal":None,"execution_enabled":False,"reasons":[],"warnings":[]}
    def reject(reason):
        out["reasons"].append(reason)
        return out
    if not isinstance(confluence,dict) or not isinstance(gate,dict):
        return reject("missing_inputs")
    if (confluence.get("source")!=VENUE or gate.get("source")!=VENUE
        or confluence.get("classification")!="okx_confluence_research_only"
        or gate.get("classification")!="independently_reconstructed_okx_paper_hypotheses"
        or not fresh(confluence.get("generated_at_utc"),now)
        or not fresh(gate.get("generated_at_utc"),now)):
        return reject("unverified_or_stale_inputs")
    close=confluence.get("m5_close_s")
    if type(close) is not int or not 0<=now.timestamp()-close<=420 or close!=(gate.get("diagnostics") or {}).get("latest_m5_close_s"):
        return reject("unsynchronized_setup")
    missing=confluence.get("missing")
    if not isinstance(missing,list) or not all(isinstance(x,str) for x in missing):
        return reject("invalid_missing_data_metadata")
    if "liquidation_heatmap" in missing:
        out["warnings"].append("liquidation_heatmap_unavailable")
    # Separate advisory context from core evidence for an independently
    # reconstructed WATCH. Paper admission stays fail-closed on core evidence.
    advisory={"macro","breadth","liquidation_heatmap","reconciled_flow_4h"}
    out["context_diagnostics"]={
        "advisory_missing":sorted(set(missing)&advisory),
        "core_missing":sorted(set(missing)-advisory),
        "conflicts":confluence.get("conflicts") or [],
        "watch_candidates":[]}
    diag=out["context_diagnostics"]
    for p in gate.get("structural_research",[]):
        if not isinstance(p,dict) or p.get("entry_mode") is not None or p.get("status")!="paper_candidate" or p.get("entry_close_utc")!=close:continue
        d=p.get("direction")
        e,s,t,c=(p.get(k) for k in ("entry","stop_loss","take_profit","cost_bps"))
        if d not in ("long","short") or not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (e,s,t,c)):continue
        if not (s<e<t if d=="long" else t<e<s):continue
        rr=(abs(t-e)-e*c/10000)/(abs(e-s)+e*c/10000)
        if rr>=2 and not diag["core_missing"]:
            diag["watch_candidates"].append({"direction":d,"entry":e,"stop_loss":s,"take_profit":t,"rr_net_estimate":rr,"classification":"WATCH_RESEARCH_NOT_PAPER_ADMISSION"})
    # Macro/breadth/heatmap and missing H4 flow are advisory for this
    # already independently reconstructed structural candidate. The confluence
    # producer always lists macro as missing, so gating on it made admission
    # unreachable. Never ignore actual conflicts or missing core evidence.
    diag["entry_gate_reasons"]=gate.get("reasons") or []
    diag["entry_gate_diagnostics"]=gate.get("diagnostics") or {}
    diag["m15_structural_gate"]=gate.get("m15_structural_gate") or {}
    if diag["advisory_missing"]:
        out["warnings"].extend("advisory_missing_"+x for x in diag["advisory_missing"] if x!="liquidation_heatmap")
    # Structural pending-limit route: price chronology is independently
    # validated by the M15 evidence gate. Delta/confluence is advisory here,
    # never a substitute for closed structure or a veto on it. Legacy OF
    # admission retains its original flow and direction requirements.
    independent=[]
    for p in gate.get("structural_research",[]):
        if not isinstance(p,dict) or p.get("status")!="paper_candidate":continue
        if p.get("model") not in ("MTF_POI_QM_M15","SESSION_SWEEP_M15_SHIFT","MAJOR_LIQUIDITY_SWEEP_M15","KEY_LEVEL_REACTION_M15"):continue
        if p.get("model") in ("MAJOR_LIQUIDITY_SWEEP_M15","KEY_LEVEL_REACTION_M15"):
            expected="major_liquidity_sweep" if p["model"]=="MAJOR_LIQUIDITY_SWEEP_M15" else "key_level_reaction"
            if p.get("context_type")!=expected or not p.get("context_evidence") or p.get("origin_pois")!=[]:continue
        if p.get("model")=="SESSION_SWEEP_M15_SHIFT":
            from src.okx_m15_structural_gate import session_monitoring_enabled
            if not session_monitoring_enabled(now):continue
        if (p.get("entry_mode")!="pending_limit_at_confirmed_shift" or
            p.get("venue_candle_close_verified") is not True or p.get("fvg_optional") is not True or
            p.get("entry_close_utc")!=close or p.get("poi_kind") not in ("OB","FVG","IFVG")):continue
        shift=p.get("shift_close_utc");available=p.get("poi_available_at")
        if (type(shift) is not int or shift%900 or not 0<=close-shift<1800 or
            type(available) is not int or available>close):continue
        d=p.get("direction")
        e,s,t,c=(p.get(k) for k in ("entry","stop_loss","take_profit","cost_bps"))
        if d not in ("long","short") or not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (e,s,t,c)):continue
        if not (s<e<t if d=="long" else t<e<s):continue
        rr=(abs(t-e)-e*c/10000)/(abs(e-s)+e*c/10000)
        if rr>=2:independent.append({**p,"rr_net_estimate":rr})
    if independent:
        latest=max(p["shift_close_utc"] for p in independent)
        candidates=[p for p in independent if p["shift_close_utc"]==latest]
        if len({p["direction"] for p in candidates})!=1:
            return reject("simultaneous_opposing_structural_candidates")
        p=min(candidates,key=lambda x:(abs(x["take_profit"]-x["entry"]),-abs(x["entry"]-x["stop_loss"])))
        out["warnings"].extend("structural_context_missing_"+x for x in diag["core_missing"])
        out["warnings"].extend("structural_context_conflict_"+x for x in diag["conflicts"])
        out["decision"]=p["direction"].upper()
        out["paper_signal"]={**p,"paper_only":True,"risk_fraction_cap":0.01,"leverage_cap":5}
        return out
    if diag["core_missing"] or diag["conflicts"]:
        return reject("incomplete_or_conflicting_evidence")
    direction=confluence.get("watch_direction")
    if direction not in ("long","short"):
        return reject("no_aligned_direction")
    candidates=[]
    for p in gate.get("structural_research",[]):
        if not isinstance(p,dict) or p.get("entry_mode") is not None or p.get("direction")!=direction or p.get("entry_close_utc")!=close or p.get("status")!="paper_candidate":
            continue
        e,s,t,c=(p.get(k) for k in ("entry","stop_loss","take_profit","cost_bps"))
        if not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (e,s,t,c)):
            continue
        if not (s<e<t if direction=="long" else t<e<s):
            continue
        rr=(abs(t-e)-e*c/10000)/(abs(e-s)+e*c/10000)
        if rr<2:continue
        candidates.append({**p,"rr_net_estimate":rr})
    if not candidates:return reject("no_structural_setup_net_rr_two")
    # Choose nearest verified target; never select a more distant target to improve RR.
    p=min(candidates,key=lambda x:(abs(x["take_profit"]-x["entry"]),-abs(x["entry"]-x["stop_loss"])))
    out["decision"]=direction.upper()
    out["paper_signal"]={**p,"paper_only":True,"risk_fraction_cap":0.01,"leverage_cap":5}
    return out
def main():
    def read(name):
        try:return json.loads((DATA/name).read_text())
        except (OSError,ValueError):return {}
    r=evaluate(read("BTC-okx-confluence-v2.json"),read("BTC-okx-entry-evidence-gate-v1.json"))
    p=DATA/"BTC-okx-paper-signal-v1.json";tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(r,indent=2)+"\n");tmp.replace(p)
    print("Paper signal preview",r["decision"],r["reasons"])
if __name__=="__main__":main()
