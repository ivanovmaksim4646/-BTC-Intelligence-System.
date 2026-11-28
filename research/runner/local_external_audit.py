"""Replay the same archive, classify v7 candidates at their exact decision close.
No trades, parameter search, or changes to the production engine."""
import json
from pathlib import Path
from collections import Counter, defaultdict
from research.baseline import replay as b
from research.baseline.dataset import START, END, stamp
from research.runner.inputs import verified_bars
from research.runner.protected_structure import ProtectedStructure,self_test
ROOT=Path("research/local-vs-external")
def pivot(p):return p._asdict() if p else None
def main():
    self_test()
    inputs=json.loads((ROOT/"inputs.json").read_text())
    rows=[dict(r,model=m) for m,v in inputs["models"].items() for r in v]
    expected=defaultdict(list)
    for r in rows:expected[r["time"]].append(r)
    bars,_=verified_bars(START,END,Path(".research-cache"))
    frames={tf:b.Frame(tf) for tf in (900,3600,14400,86400)}
    structures={tf:ProtectedStructure() for tf in frames}
    found=[]
    for x in bars:
        now=x.t+300;state=None
        for tf,f in frames.items():
            bar=f.feed(x)
            if bar is None:continue
            st=structures[tf]
            before=dict(trend=st.trend,protected=pivot(st.protected),external=pivot(st.external))
            prior=list(f.pivots)
            _,legacy,_=f.close(bar,now)
            event=st.close(bar,now,f.last)
            if tf==900:
                state=(bar,before,prior,legacy,event,st.trend)
        if now not in expected:continue
        assert state is not None
        bar,before,prior,legacy,event,after=state
        for r in expected[now]:
            d=r["d"];assert legacy==d,(now,legacy,d)
            kind=event["kind"] if event else "no_new_event"
            same_direction=bool(event and event["direction"]==d)
            reversal=kind=="reversal_shift" and same_direction
            matching_neckline=bool(reversal and r["neckline"] is not None and abs(event["pivot"].px-r["neckline"])<1e-8)
            details=dict(r,utc=b.utc(now),close_price=bar.c,external_before=before,external_after=after,
                         event_kind=kind,event_direction=event["direction"] if event else None,
                         event_pivot=pivot(event["pivot"]) if event else None,protected_reversal=reversal,
                         matching_neckline=matching_neckline,
                         htf_bias_v8={str(tf):structures[tf].trend for tf in (3600,14400,86400)})
            if r["model"].startswith("QM"):
                pp=r["qm_pivots"]
                assert pp and len(pp)==3
                a,n,h=pp
                assert (a["side"],n["side"],h["side"])==(-d,d,-d)
                assert a["t"]<n["t"]<h["t"]<bar.t
                assert d*(h["px"]-a["px"])<0 and d*(bar.c-n["px"])>0
                assert all(any(q.t==p["t"] and q.px==p["px"] and q.side==p["side"] for q in prior) for p in pp)
                details["local_qm_geometry_verified"]=True
            found.append(details)
    assert len(found)==len(rows)
    def aggregate(rs):
        return dict(n=len(rs),retained=sum(r["in_v8"] for r in rs),
                    protected_reversal=sum(r["protected_reversal"] for r in rs),
                    protected_same_neckline=sum(r["matching_neckline"] for r in rs),
                    external_gate_block=sum(not r["protected_reversal"] for r in rs),
                    categories=dict(Counter(r["event_kind"] for r in rs)),
                    rr_pass=sum(r["rr"] is not None and r["rr"]>=2 for r in rs),
                    rr_pass_external_block=sum(r["rr"] is not None and r["rr"]>=2 and not r["protected_reversal"] for r in rs))
    unique={}
    for r in found:unique[(r["time"],r["d"])]=r
    summary=dict(classification="diagnostic_not_trading",sources=inputs["source_runs"],all_model_observations=aggregate(found),
                 unique_shift_times=aggregate(list(unique.values())),
                 by_model={m:aggregate([r for r in found if r["model"]==m]) for m in inputs["models"]},
                 qm_cases=[r for r in found if r["model"].startswith("QM")],
                 limitations=["v7 POI eligibility and RR are taken from the pinned audit; no assertion of discretionary validity.",
                              "The paired replay verifies exact legacy and protected M15 events, not a new entry strategy.",
                              "Some candidate differences arise from H1/H4 context or the account being busy, not only M15.",
                              "Models overlap; unique shift times are not unique valid trades."])
    (ROOT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    (ROOT/"classified.json").write_text(json.dumps(found,separators=(",",":"),allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="qm_cases"},indent=2))
if __name__=="__main__":main()
