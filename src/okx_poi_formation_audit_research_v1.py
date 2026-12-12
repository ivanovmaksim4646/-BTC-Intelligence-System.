"""Audit actual entry POI formation in the #9 annual journal, not a new portfolio."""
import bisect, json, hashlib
from collections import defaultdict, Counter
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src.okx_entry_evidence_gate_v1 import prior_poi_zones, confirmed_pivots
from src.okx_m15_structural_gate import ob_zones
from src.okx_fvg_width_research_v1 import allowed

SOURCE=Path("research/fvg-width-comparison-results/365-day-extended.json")
OUT=Path("research/poi-formation-audit-results/365-day-audit.json")
STEPS={"15m":900,"1h":3600,"4h":14400,"1d":86400}

def before(bars, step, close):
    return [b for b in bars if b["t"]+step<=close][-299:]

def sweep(bars,step,first,last,direction):
    short=direction=="short";key="h" if short else "l"
    pivots=confirmed_pivots(bars,step,"long" if short else "short",last+step)
    for i,b in enumerate(bars):
        if not first-2*step<=b["t"]<=last:continue
        for p in reversed(pivots):
            level=p["level"]
            if p["confirmed_at"]>b["t"]:continue
            if not (b["h"]>level>b["c"] if short else b["l"]<level<b["c"]):continue
            if any((v[key]>=level if short else v[key]<=level) for v in bars[:i] if v["t"]>=p["pivot_at"]+step):continue
            if any((v[key]>b[key] if short else v[key]<b[key]) for v in bars[i+1:]):continue
            return {"pivot":level,"pivot_open":p["pivot_at"],"sweep_open":b["t"],"sweep_extreme":b[key]}
    return None

def audit(row,history):
    tf=row["entry_poi_tf"];step=STEPS[tf];formed=row["entry_poi_formed"];kind=row["poi_kind"];direction=row["direction"]
    first=formed-2*step if kind=="FVG" else formed
    last=formed if kind=="FVG" else formed+step
    close=last+step
    bars=before(history[tf],step,close)
    # Exact formation geometry must reproduce from closed candles.
    matches=(prior_poi_zones(bars,step,close,direction) if kind=="FVG" else ob_zones(bars,step,close,direction))
    found=any(z["kind"]==kind and z["formed"]==formed and z["low"]==row["entry_poi_low"] and z["high"]==row["entry_poi_high"] for z in matches)
    evidence={"id":row["id"],"kind":kind,"tf":tf,"status":row["status"],"r":row.get("r_multiple",0),"entry":row["entry"],"formed":formed,"formation_verified":found}
    if not found or len(bars)<7:return {**evidence,"category":"unknown_geometry_or_history"}
    sw=sweep(bars,step,first,last,direction)
    # Initial higher POI must be available before the actual contact candle;
    # all tests use only closed data, not the later QM head or trade entry.
    contacts=[];missing=[]
    for htf,hstep in STEPS.items():
        if hstep<=step:continue
        if htf not in history:missing.append(htf);continue
        hbars=before(history[htf],hstep,close)
        if len(hbars)<30:missing.append(htf);continue
        for b in bars:
            if not first-2*step<=b["t"]<=last:continue
            pre=before(hbars,hstep,b["t"])
            for z in prior_poi_zones(pre,hstep,b["t"],direction)+ob_zones(pre,hstep,b["t"],direction):
                if not allowed(z,hstep):continue
                if b["l"]>z["high"] or b["h"]<z["low"]:continue
                long=direction=="long"
                # Reject prior full fills or far-edge closes on observed data.
                prior=[v for v in pre+bars if z["available_at"]<=v["t"]<b["t"]]
                if z["kind"]=="FVG" and any(v["l"]<=z["low"] if long else v["h"]>=z["high"] for v in prior):continue
                if any(v["c"]<z["low"] if long else v["c"]>z["high"] for v in prior):continue
                if any(v["c"]<z["low"] if long else v["c"]>z["high"] for v in bars if b["t"]<=v["t"]<=last):continue
                contacts.append({"tf":htf,"kind":z["kind"],"low":z["low"],"high":z["high"],"formed":z["formed"],"available_at":z["available_at"],"contact_open":b["t"]})
    qualified=any(z["kind"] in ("FVG","IFVG") for z in contacts)
    category="sweep_and_higher_gap" if sw and qualified else "sweep" if sw else "higher_gap" if qualified else "unknown_higher_history" if missing else "higher_OB_only" if contacts else "no_detected_support"
    return {**evidence,"category":category,"sweep":sw,"higher_contacts":contacts,"higher_history_missing":missing}

def main():
    report=json.loads(SOURCE.read_text())
    rows=[r for r in report["journal"] if r["poi_kind"] in ("OB","FVG")]
    start=base.utc_date(base.START);end=base.utc_date(base.END)
    history={tf:base.download(tf,start,end) for tf in ("15m","1h","4h")}
    # Exact same input data as #9 for all its audited resolutions.
    for tf,bars in history.items():
        digest=hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()
        if digest!=report["history"][tf]["sha256"]:raise ValueError("history mismatch "+tf)
    base.FRAMES["1d"]=("1Dutc",86400)
    try:history["1d"]=base.download("1d",start,end)
    except Exception as exc:print("D1 unavailable",repr(exc),flush=True)
    evidence=[audit(r,history) for r in rows]
    groups=defaultdict(list)
    for x in evidence:groups[x["kind"]+"/"+x["tf"]+"/"+x["category"]].append(x)
    summary={k:{"orders":len(v),"statuses":dict(Counter(x["status"] for x in v)),"total_r":sum(x["r"] for x in v)} for k,v in sorted(groups.items())}
    result={"scope":"entry POI formation, same-TF prior 2-right unswept pivot reclaim within 2 candles before first through confirmation; higher valid zone contacts in same window, OB proxy separately; not certified ICT; no historical order flow","count":len(evidence),"summary":summary,"evidence":evidence}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"count":len(evidence),"summary":summary}),flush=True)
if __name__=="__main__":main()
