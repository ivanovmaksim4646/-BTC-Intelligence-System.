"""Every v9 net-RR rejection: causal chart geometry and counterfactual paths.
No trading, no SL optimization, no changes to signal engine.
"""
import json, math
from collections import Counter, defaultdict, deque
from datetime import datetime
from pathlib import Path
from statistics import median
from research.baseline import replay as b
from research.baseline.dataset import START, END, stamp
from research.runner.inputs import verified_bars, verified_funding
from research.runner.protected_structure import ProtectedStructure
from research.runner.confirmed_filters import protection_trigger
from research.runner.local_context_shift import reaction_reversal
from research.runner.risk_profile_replay import ALLOWED_POI, TTL, hit, stop_hit
ROOT=Path("research/risk-results")
OUT=Path("research/rr-forensics")
FEE=.0005;SLIP=.0002;HORIZON=72*3600
def ts(s):return int(datetime.fromisoformat(s).timestamp())
def touch(x,e):return x.l<=e<=x.h
def med(xs):return median(xs) if xs else None
def rr(d,e,s,tp):
    en=e*(1+d*SLIP);st=s*(1-d*SLIP);target=tp*(1-d*SLIP)
    loss=d*(en-st)+FEE*(en+st)
    gain=d*(target-en)-FEE*(en+target)
    return gain/loss if loss>0 else None
def zone(v):return b.Zone(v["kind"],v["side"],v["lo"],v["hi"],v["born"]) if v else None
def actual_bounds(pivots,bar,tf):
    hi=next((p for p in reversed(pivots) if p.side==1),None)
    lo=next((p for p in reversed(pivots) if p.side==-1),None)
    if not hi or not lo or hi.px<=lo.px:return None
    return dict(high=hi.px,low=lo.px,high_utc=b.utc(hi.t),low_utc=b.utc(lo.t),frame=tf)
def proposed_range(entry,r):
    return (entry-r["low"])/(r["high"]-r["low"]) if r else None
class Trial:
    def __init__(self,row,target,label,major=False):
        self.row=row;self.i=row["idea"];self.d=self.i["d"];self.s=row["initial_sl"];self.e=self.i["entry_limit"]
        self.tp=target;self.label=label;self.major=major;self.fta=row["targets"]["fta"];self.fta=min(self.fta,target) if self.d==1 else max(self.fta,target)
        self.t=self.i["shift_time"];self.expiry=self.t+TTL;self.pos=False;self.done=False;self.be=False
        self.funding=0;self.mfe=0;self.mae=0;self.active_stop=self.s
        self.market=row["model"].startswith("IB_")
        self.z=zone(self.i.get("zone"));self.local=zone(self.i.get("local_zone"))
        self.info=dict(target=target,target_kind=label,fta=self.fta,stop=self.s,planned_rr=rr(self.d,self.e,self.s,target),
                       hypothetical=True,entry=None,entry_utc=None,exit_utc=None,fta_utc=None,be_utc=None,
                       local_opposite_after_fta_utc=None,events=[])
    def finish(self,why,t,price=None):
        self.done=True;self.info.update(outcome=why,exit_utc=b.utc(t),exit=price,mfe_before_exit_bar_R=self.mfe,mae_before_exit_bar_R=self.mae)
        if self.pos and price is not None:
            d=self.d;en=self.e*(1+d*SLIP);out=price*(1-d*SLIP);st=self.s*(1-d*SLIP)
            risk=d*(en-st)+FEE*(en+st)
            self.info["net_R"]=(d*(out-en)-FEE*(en+out)+self.funding)/risk if risk>0 else None
    def open(self,x,raw):
        self.e=raw;self.pos=True;self.fill_t=x.t
        self.info.update(entry=raw,entry_utc=b.utc(x.t),actual_rr=rr(self.d,raw,self.s,self.tp))
        self.info["events"].append(["fill",b.utc(x.t),raw])
    def precheck(self,x):
        d=self.d
        if stop_hit(d,x,self.s):self.finish("stop_breached_at_decision",self.t)
        elif d*(x.c-self.tp)>=0:self.finish("target_already_reached_at_decision",self.t)
        elif not self.market and d*(x.c-self.e)<=0:self.finish("not_prospective_retest",self.t)
        elif not self.market and d*(x.c-self.fta)>=0:self.finish("FTA_already_reached_at_decision",self.t)
    def step(self,x,frames,filled,funding,end):
        d=self.d;now=x.t+300
        if self.done:return
        if self.pos and x.t in funding:
            rate,mark=funding[x.t];self.funding-=d*rate*mark
        if not self.pos:
            if self.market:
                # Match original next-open validity, deliberately waive
                # only the RR gate. No invalid open counted as a fill.
                if d*(x.o-self.s)<=0 or d*(self.fta-x.o)<=0 or rr(d,x.o,self.s,self.tp) is None:
                    self.finish("market_open_invalid",x.t);return
                self.open(x,x.o)
            else:
                valid=(self.z is None or (self.z in frames[self.i["poi_tf"]].zones and self.z not in filled))
                if self.local is not None and self.local not in frames[900].zones:valid=False
                crossed=touch(x,self.e)
                if not valid:self.finish("pending_POI_invalidated",now);return
                if x.t>=self.expiry:self.finish("expired_limit",x.t);return
                if hit(d,x,self.fta) or stop_hit(d,x,self.s):
                    self.finish("ambiguous_fill_censored" if crossed else "FTA_before_fill" if hit(d,x,self.fta) else "SL_before_fill",now);return
                if crossed:self.open(x,self.e)
        if not self.pos:return
        if d*(x.o-self.active_stop)<=0:
            self.finish("BE" if self.be and x.o==self.e else "gap_SL",now,x.o);return
        if stop_hit(d,x,self.active_stop):
            self.finish("BE" if self.be else "SL",now,self.active_stop);return
        if hit(d,x,self.tp):
            self.finish("TP",now,self.tp);return
        risk=abs(self.e-self.s)
        if x.t>self.fill_t:
            self.mfe=max(self.mfe,d*((x.h if d==1 else x.l)-self.e)/risk)
            self.mae=max(self.mae,-d*((x.l if d==1 else x.h)-self.e)/risk)
        if now>=min(end,self.fill_t+HORIZON):self.finish("horizon_mark",now,x.c)
    def after_close(self,x,shifts,prior,pivots,m15bar):
        if self.done or not self.pos:return
        d=self.d;now=x.t+300
        if x.t>self.fill_t and hit(d,x,self.fta) and not self.info["fta_utc"]:
            self.info["fta_utc"]=b.utc(now);self.info["events"].append(["FTA",b.utc(now),self.fta])
        if not self.info["fta_utc"]:return
        # Diagnostic local opposing reaction, not applied to actual v9 management.
        if m15bar is not None and self.info["local_opposite_after_fta_utc"] is None:
            ev=reaction_reversal(-d,m15bar,prior,pivots,ts(self.info["fta_utc"])-300)
            if ev and d*(x.c-self.e)>0:
                self.info["local_opposite_after_fta_utc"]=b.utc(now)
        if self.be:return
        distance=max(0,d*(self.fta-self.e)/abs(self.e-self.s))
        tf=next((k for k in (900,300) if protection_trigger(d,distance,True,shifts.get(k),k,k in shifts)),None)
        if tf and d*(x.c-self.e)>0:
            self.be=True;self.active_stop=self.e
            self.info.update(be_utc=b.utc(now),be_tf=tf)
            self.info["events"].append(["BE",b.utc(now),self.e])
def main():
    pointer=json.loads((ROOT/"latest.json").read_text())
    assert pointer=={"input_commit":"23e4c9a71989a562641571aeab2072487b976f02","run_id":"46173870583"}
    audits=json.loads((ROOT/"structural-audit.json").read_text())
    cases=[dict(r,model=m) for m,v in audits.items() for r in v if "net_rr_below_two" in r["events"]]
    assert len(cases)==663
    bars,_=verified_bars(START,END,Path(".research-cache"));start,end=stamp(START),stamp(END)
    funding=verified_funding(start,end)
    first=bars[0].t
    def period(lo,hi):return bars[max(0,(lo-first+299)//300):max(0,(hi-first+299)//300)]
    bytime=defaultdict(list)
    for k,r in enumerate(cases):
        r["id"]=k+1;bytime[r["idea"]["shift_time"]].append(r)
    frames={tf:b.Frame(tf) for tf in b.FRAMES};st={tf:ProtectedStructure() for tf in frames}
    filled=set();active=[];history=deque(maxlen=32)
    for x in bars:
        now=x.t+300
        for f in frames.values():
            for z in f.zones:
                if z.kind in ("FVG","IFVG") and z.born<=x.t and (x.l<=z.lo if z.side==1 else x.h>=z.hi):filled.add(z)
        for tr in active:tr.step(x,frames,filled,funding,end)
        shifts={};m15=None;prior=[];pivots=[]
        for tf,f in frames.items():
            bar=f.feed(x)
            if bar is None:continue
            if tf==900:prior=list(history);pivots=list(f.pivots);m15=bar
            f.close(bar,now);event=st[tf].close(bar,now,f.last)
            if event and event["kind"]=="reversal_shift":shifts[tf]=event["direction"]
        filled.intersection_update(z for f in frames.values() for z in f.zones)
        for tr in active:tr.after_close(x,shifts,prior,pivots,m15)
        active=[tr for tr in active if not tr.done]
        if m15:history.append(m15)
        for r in bytime.get(now,[]):
            i=r["idea"];d=i["d"];e=i["entry_limit"];s=r["initial_sl"];z=i.get("zone");local=i.get("local_zone")
            assert m15 is not None and abs(x.c-i["shift_price"])<1e-6
            assert abs(rr(d,e,s,r["targets"]["target"])-r["net_rr"])<1e-8
            risk=abs(e-s);assert risk>0
            geom=dict(shift_close=x.c,shift_body_close_beyond_neckline=(d*(x.c-i["broken_pivot"])>0 if i.get("broken_pivot") is not None else None),
                      entry_to_shift_pct=100*d*(x.c-e)/e,entry_to_head_pct=100*d*(e-i["anchor"])/e,
                      entry_in_MTF_POI=bool(z and z["lo"]<=e<=z["hi"]),entry_beyond_MTF_near_edge_pct=100*max(0,d*(e-(z["hi"] if d==1 else z["lo"])))/e if z else None,
                      entry_wrong_side_MTF_POI=bool(z and d*(e-(z["lo"] if d==1 else z["hi"]))<0),
                      shift_to_entry_R=d*(x.c-e)/risk,head_to_shift_min=(now-i["local_head"]["t"])/60 if i.get("local_head") else None,
                      local_POI_formed_minutes_ago=(now-local["born"])/60 if local else None,
                      fta_distance_R=d*(r["targets"]["fta"]-e)/risk,
                      htf_ranges={},range_position={})
            for tf in (3600,14400,86400):
                bounds=actual_bounds(list(frames[tf].pivots),x,tf)
                geom["htf_ranges"][str(tf)]=bounds;geom["range_position"][str(tf)]=proposed_range(e,bounds)
            geom["htf_bias"]={str(tf):st[tf].trend for tf in (3600,14400,86400)}
            geom["aligned_htf_count"]=sum(v==d for v in geom["htf_bias"].values())
            r["geometry"]=geom
            tr=Trial(r,r["targets"]["target"],r["targets"]["target_kind"])
            tr.precheck(x);r["original_trial"]=tr.info
            if not tr.done:active.append(tr)
            maj=r.get("diagnostic_major_target")
            if maj:
                alt=Trial(r,maj["price"],maj["kind"],True);alt.precheck(x);r["major_trial"]=alt.info
                if not alt.done:active.append(alt)
            else:r["major_trial"]=None
    for tr in active:tr.finish("archive_end_unresolved",end)
    # Independent raw price-path diagnostic after a hypothetical original fill:
    # hold the structural SL constant, ignore FTA/BE/TP exits, stop first.
    # This is not a management or profitability claim.
    for r in cases:
        trial=r["original_trial"];alt=r["major_trial"];source=trial if trial["entry_utc"] else alt if alt and alt["entry_utc"] else None
        if source is None:r["raw_path"]=None;continue
        d=r["idea"]["d"];e=source["entry"];s=r["initial_sl"];risk=abs(e-s)
        en=e*(1+d*SLIP);stp=s*(1-d*SLIP)
        loss=d*(en-stp)+FEE*(en+stp)
        # Exact two-R net theoretical price, not a selected liquidity level.
        raw2=(2*loss+(d+FEE)*en)/((d-FEE)*(1-d*SLIP))
        target=r["targets"]["target"];maj=r.get("diagnostic_major_target")
        path=dict(origin_trial="original" if source is trial else "major",entry=e,entry_utc=source["entry_utc"],
                  theoretical_net_2R=raw2,first_SL=None,first_original_TP=None,first_major_TP=None,first_2R=None,mfe_R=0,mae_R=0)
        for x in period(ts(source["entry_utc"]),min(end,ts(source["entry_utc"])+HORIZON)):
            if stop_hit(d,x,s):
                path["first_SL"]=b.utc(x.t+300);break
            if hit(d,x,target) and not path["first_original_TP"]:path["first_original_TP"]=b.utc(x.t+300)
            if maj and hit(d,x,maj["price"]) and not path["first_major_TP"]:path["first_major_TP"]=b.utc(x.t+300)
            if hit(d,x,raw2) and not path["first_2R"]:path["first_2R"]=b.utc(x.t+300)
            if x.t>ts(source["entry_utc"]):
                path["mfe_R"]=max(path["mfe_R"],d*((x.h if d==1 else x.l)-e)/risk)
                path["mae_R"]=max(path["mae_R"],-d*((x.l if d==1 else x.h)-e)/risk)
        r["raw_path"]=path
    def aggregate(rs):
        paths=[r["raw_path"] for r in rs if r["raw_path"]]
        originals=[r["original_trial"] for r in rs]
        majors=[r["major_trial"] for r in rs if r["major_trial"] is not None and r["diagnostic_major_target"]["net_rr"]>=2]
        def trials(v):
            fills=[t for t in v if t["entry_utc"]]
            return dict(n=len(v),filled=len(fills),outcomes=dict(Counter(t["outcome"] for t in v)),
                        fta_tested=sum(bool(t["fta_utc"]) for t in fills),be_activated=sum(bool(t["be_utc"]) for t in fills),
                        local_reversal_before_or_without_external_BE=sum(bool(t["local_opposite_after_fta_utc"] and (not t["be_utc"] or t["local_opposite_after_fta_utc"]<t["be_utc"])) for t in fills),
                        median_fill_delay_min=med([(ts(t["entry_utc"])-r["idea"]["shift_time"])/60 for r in rs for t in [r["original_trial"]] if t["entry_utc"]]) if v is originals else None,
                        median_net_R=med([t["net_R"] for t in fills if t.get("net_R") is not None]))
        return dict(n=len(rs),gross_ge_2=sum(r["gross_rr"]>=2 for r in rs),
                    median_net_rr=med([r["net_rr"] for r in rs]),median_sl_pct=med([r["stop_distance_pct"] for r in rs]),
                    median_tp_pct=med([r["target_distance_pct"] for r in rs]),
                    median_entry_shift_pct=med([r["geometry"]["entry_to_shift_pct"] for r in rs]),
                    median_head_to_shift_min=med([r["geometry"]["head_to_shift_min"] for r in rs if r["geometry"]["head_to_shift_min"] is not None]),
                    entry_inside_MTF_POI=sum(r["geometry"]["entry_in_MTF_POI"] for r in rs),
                    entry_beyond_MTF_near_edge=sum(r["geometry"]["entry_beyond_MTF_near_edge_pct"] is not None and r["geometry"]["entry_beyond_MTF_near_edge_pct"]>0 for r in rs),
                    entry_wrong_side_MTF_POI=sum(r["geometry"]["entry_wrong_side_MTF_POI"] for r in rs),
                    htf_alignment=dict(Counter(str(r["geometry"]["aligned_htf_count"]) for r in rs)),
                    range_position={str(tf):dict(Counter("unknown" if (v:=r["geometry"]["range_position"][str(tf)]) is None else "outside" if v<0 or v>1 else "discount" if v<.5 else "premium" for r in rs)) for tf in (3600,14400,86400)},
                    entry_unfavorable_half={str(tf):sum((v:=r["geometry"]["range_position"][str(tf)]) is not None and 0<=v<=1 and r["idea"]["d"]*(v-.5)>0 for r in rs) for tf in (3600,14400,86400)},
                    target_types=dict(Counter(r["targets"]["target_kind"] for r in rs)),
                    original=trials(originals),major_net_rr_ge_2=trials(majors),
                    raw_path=dict(n=len(paths),initial_stop_hit=sum(bool(p["first_SL"]) for p in paths),
                                  original_TP_before_SL=sum(bool(p["first_original_TP"]) for p in paths),
                                  major_TP_before_SL=sum(bool(p["first_major_TP"]) for p in paths),
                                  theoretical_2R_before_SL=sum(bool(p["first_2R"]) for p in paths),median_mfe_R=med([p["mfe_R"] for p in paths])))
    key=lambda r:(r["idea"]["shift_time"],r["idea"]["d"],r["idea"]["entry_limit"],r["initial_sl"],r["targets"]["target"])
    distinct={}
    for r in cases:distinct.setdefault(key(r),r)
    assert len(distinct)==324
    summary=dict(classification="counterfactual_only",source=pointer,all=aggregate(cases),unique_geometry=aggregate(list(distinct.values())),
                 by_model={m:aggregate([r for r in cases if r["model"]==m]) for m in audits},
                 limitations=["663 rejected decisions, 324 distinct time/side/entry/SL/TP geometries; models can have different POI or FTA even for identical geometry.",
                              "No actual trade exists for any case; only RR admission bypassed for diagnostic trials. 72h path cap, conservative stop-first and ambiguous fill censoring.",
                              "Major target is the already recorded first major liquidity, never chosen retrospectively for its RR; 271 model observations pass original planned net RR.",
                              "Range midpoint uses last causally confirmed H1/H4/D1 pivot high/low; not proof of discretionary dealing-range validity.",
                              "Raw path ignores original target and BE, holds original structural stop unchanged, and measures 2R only as a theoretical threshold.",
                              "Archived Binance USD-M OHLC/taker volume, not full order book/CVD. Charts are generated, not visually hand-labeled."])
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    (OUT/"cases.json").write_text(json.dumps(cases,separators=(",",":"),allow_nan=False)+"\n")
    # Chart viewer uses exact M5 archive; draws each case lazily with MTF
    # context plus M15 and M5 price path, all 663 cases selectable.
    chart_data=[list(x[:5]) for x in bars]
    from research.runner.rr_forensic_charts import render
    render(OUT,cases,chart_data)
    print(json.dumps({k:v for k,v in summary.items() if k not in ("by_model",)},indent=2))
if __name__=="__main__":main()
