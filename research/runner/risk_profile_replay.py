"""Research-only SL/TP comparison on the pinned Binance USD-M archive.

Reuses baseline Frame/POI/QM and verified input reader. Ten configured independent
accounts with one fixed buffer and auditable structural decisions. This is a new research proxy, not the live OKX signal algorithm.
No order submission, no changes to main, no historical CVD/orderbook claims.
"""
import json
import math
from collections import Counter, deque
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo
from research.baseline import replay as b
from research.baseline.dataset import START, END, stamp
from research.runner.inputs import verified_bars, verified_funding
from research.runner.confirmed_filters import protection_trigger
from research.runner.protected_structure import ProtectedStructure, self_test as test_protected_structure
from research.runner.local_context_shift import local_reversal, reaction_reversal, self_test as test_local_shift
from research.runner.impulse_context import Impulse, MODES as FIB_MODES, context as impulse_context, linked_zone, self_test as test_impulse

from research.runner.journal_context import CalendarStructure, context as journal_context, priority, self_test as test_journal

UTC=ZoneInfo("UTC")
PL=ZoneInfo("Europe/Warsaw")
LONDON=ZoneInfo("Europe/London")
NY=ZoneInfo("America/New_York")
DAY=86400
BUFFERS=(3,)  # Existing production buffer; not optimized.
MODELS=("QM_M15",)+tuple(f"OF_{tf}_{variant}" for tf in ("M5","M15","H1","H4") for variant in ("base","weak"))+("IB_M15_market",)
TTL=10800  # Research convention: same three-hour setup lifetime.
MAX_AGE=10800
ALLOWED_POI={"OB","FVG","IFVG","Rejection"}

def active_sessions(t):
    x=datetime.fromtimestamp(t,UTC)
    p=x.astimezone(PL);l=x.astimezone(LONDON);n=x.astimezone(NY)
    names=[]
    if 2<=p.hour<8:names.append("Asia")
    if 8<=l.hour<10:names.append("London")
    if 8<=n.hour<11:names.append("NY")
    return names or ["outside_configured_windows"]

def hit(direction,bar,level):
    return bar.h>=level if direction==1 else bar.l<=level

def stop_hit(direction,bar,level):
    return bar.l<=level if direction==1 else bar.h>=level

class Levels:
    """Only levels confirmed before evaluation, removed on first wick touch."""
    def __init__(self):
        self.live=set()
        self.ranges={}
        self.sweeps={1:None,-1:None}
        self.session_pairs={}
    def add(self,side,price,label,external):
        self.live.add((side,price,label,external))
    def bar(self,x):
        now=x.t+300
        u=datetime.fromtimestamp(x.t,UTC)
        p=u.astimezone(PL); l=u.astimezone(LONDON); n=u.astimezone(NY)
        ranges={
            "day":(u.date(),u.hour==0 and u.minute==0),
            "month":((u.year,u.month),u.day==1 and u.hour==0 and u.minute==0),
            "Asia":(p.date() if 2<=p.hour<8 else None,p.hour==2 and p.minute==0),
            "London":(l.date() if 8<=l.hour<10 else None,l.hour==8 and l.minute==0),
            "NY":(n.date() if 8<=n.hour<11 else None,n.hour==8 and n.minute==0),
        }
        for label,(key,first) in ranges.items():
            old=self.ranges.get(label)
            if old and old[0]!=key:
                if old[3]:
                    hi,lo={"day":("PDH","PDL"),"month":("PMH","PML")}.get(label,(label+" high",label+" low"))
                    self.add(1,old[1],hi,True);self.add(-1,old[2],lo,True)
                    if label in ("Asia","London","NY"):
                        self.session_pairs[(1,old[1],hi,True)]=(old[2],lo)
                        self.session_pairs[(-1,old[2],lo,True)]=(old[1],hi)
                self.ranges.pop(label)
                old=None
            if key is not None:
                self.ranges[label]=(key,max(old[1],x.h),min(old[2],x.l),old[3]) if old else (key,x.h,x.l,first)
        for d,s in list(self.sweeps.items()):
            if s and (now-s["close"]>MAX_AGE or (x.h>s["extreme"] if d==-1 else x.l<s["extreme"])):
                self.sweeps[d]=None
        touched=[v for v in self.live if hit(v[0],x,v[1])]
        for side,price,label,external in sorted(touched,key=lambda v:(v[0],v[1],v[2],v[3])):
            self.live.remove((side,price,label,external))
            pair=self.session_pairs.pop((side,price,label,external),None)
            if external and side*(x.c-price)<0 and (x.h>price if side==1 else x.l<price):
                d=-side
                proposal={"close":now,"level":price,"label":label,"extreme":x.h if side==1 else x.l,"opposite_session_level":pair}
                old=self.sweeps[d]
                if old is None or old["close"]!=now or side*(price-old["level"])>0:
                    self.sweeps[d]=proposal
    def pivot(self,p,tf):
        if p and tf>=900:
            self.add(p.side,p.px,"swing "+str(tf//60)+"m",tf>=3600)

def major_objective(d,entry,impulses,structures,levels,now):
    """V19 hypothesis: intact, confirmed H4/D1 impulse tip during aligned correction.
    Use only live liquidity at decision time; no RR or future outcome input.
    """
    for tf in (86400,14400):
        leg=impulses[tf].at(now)
        if not leg or structures[tf].trend!=d or leg["d"]!=d:
            continue
        if leg["phase"]!="correction" or leg.get("sweep_at") is not None:
            continue
        px=leg["extreme"]
        label="swing "+str(tf//60)+"m"
        if d*(px-entry)>0 and (d,px,label,True) in levels.live:
            return {"direction":d,"objective":(px,label),"timeframe":tf}
    return None

def structural_targets(d,entry,frames,levels,filled,shift_price=None,shift_time=None,first_tests=None,fixed_target=None,context_sweep=None,major_target_context=None):
    """External target is chosen by structure BEFORE RR, not by desired R."""
    pivot=frames[900].last.get(d)
    boundary=pivot.px if pivot and d*(pivot.px-entry)>0 else entry
    profits=[(px,label,ext) for side,px,label,ext in levels.live if side==d and d*(px-entry)>0]
    external=[(px,label) for px,label,ext in profits if ext and d*(px-boundary)>=0]
    external.sort(key=lambda v:(abs(v[0]-entry),v[1]))
    if fixed_target is None:
        if not external:return None,"no_external_liquidity"
        tp,target_kind=external[0]
        pair=context_sweep.get("opposite_session_level") if context_sweep else None
        if pair and tuple(pair) in external:
            tp,target_kind=pair
        policy="opposite_swept_session_range" if pair and tuple(pair)==(tp,target_kind) else "nearest_external_fallback"
        # V19 research hypothesis only: an explicitly identified objective must
        # already be live and beyond the structural boundary. Never select by RR.
        if policy=="nearest_external_fallback" and major_target_context:
            objective=major_target_context.get("objective")
            if (major_target_context.get("direction")==d and objective and
                tuple(objective) in external and objective[1] in
                ("PDH","PDL","PMH","PML","swing 240m","swing 1440m")):
                tp,target_kind=objective
                policy="explicit_major_objective_research"
    else:
        tp,target_kind=fixed_target
        if d*(tp-entry)<=0:return None,"invalid_range_target"
        policy="fixed_IB_boundary"
    fta_candidates=[(px,label,None) for px,label,_ in profits if d*(tp-px)>=0]
    fta_candidates.append((tp,target_kind,None))
    overlaps=[]
    shift_inside=[]
    tested_ignored=[]
    first_tests={} if first_tests is None else first_tests
    # Distinguish the confirmed shift CLOSE from a hypothetical limit price.
    # An opposing zone formed after the shift cannot retrospectively veto it.
    for tf in (900,3600,14400,86400):
        for z in frames[tf].zones:
            if z.kind not in ALLOWED_POI or z in filled or z.side==d:continue
            first=first_tests.get((tf,z))
            zone=dict(kind=z.kind,tf=tf,low=z.lo,high=z.hi,formed_utc=b.utc(z.born),
                      first_test_utc=b.utc(first) if first is not None else None)
            if (shift_price is not None and shift_time is not None and z.born<shift_time
                    and z.lo<=shift_price<=z.hi and (first is None or first>=shift_time)):
                shift_inside.append(zone)
            if first is not None:
                tested_ignored.append(zone)
                continue
            if z.lo<=entry<=z.hi:
                # A limit in a live opposing zone needs a fresh post-
                # invalidation setup; retain precise evidence for review.
                overlaps.append(zone)
                continue
            edge=z.lo if d==1 else z.hi
            if d*(edge-entry)>0 and d*(tp-edge)>=0:
                fta_candidates.append((edge,"opposing_"+z.kind+"_"+str(tf//60)+"m",zone))
    fta,fta_kind,fta_zone=min(fta_candidates,key=lambda v:(abs(v[0]-entry),v[1]))
    result=dict(target=tp,target_kind=target_kind,fta=fta,fta_kind=fta_kind,fta_zone=fta_zone,
                external_boundary=boundary,overlap_zones=overlaps,shift_inside_zones=shift_inside,
                previously_tested_ignored_count=len(tested_ignored),
                target_ladder=[{"price":p,"kind":k} for p,k in external[:12]],target_policy=policy)
    if shift_inside:return result,"shift_inside_active_fta"
    if overlaps:return result,"limit_inside_active_opposing_zone"
    return result,None

class Account:
    def __init__(self,model,buffer,fee,slip,fib_mode="control"):
        self.model=model;self.buffer=buffer;self.fee=fee;self.slip=slip
        self.fib_mode=fib_mode
        self.name=f"{model}_B{buffer:02d}"+("" if fib_mode=="control" else "_"+fib_mode.upper())
        self.equity=1000.;self.peak=1000.;self.dd=0.
        self.setup=None;self.pending=None;self.pos=None;self.ready=None
        self.rows=[];self.rejects=Counter();self.events=0;self.audit=[];self.current_audit=None
    def idle(self):return self.setup is None and self.pending is None and self.pos is None and self.ready is None
    def reject(self,why):
        self.rejects[why]+=1
        if self.current_audit is not None:
            self.current_audit["events"].append(why)
    def audit_idea(self,idea,targets,now):
        clean={k:(v._asdict() if hasattr(v,"_asdict") else v) for k,v in idea.items()}
        self.current_audit={"at_utc":b.utc(now),"idea":clean,"targets":targets,"events":[]}
        self.audit.append(self.current_audit)
    def propose(self,idea,targets,now,bar):
        self.events+=1
        self.audit_idea(idea,targets,now)
        if not targets:self.reject("no_target");return
        d=idea["d"];e=idea["entry_limit"]
        s=idea["anchor"]*(1-d*self.buffer/10000)
        if d*(e-s)<=0:self.reject("invalid_stop");return
        self.current_audit["initial_sl"]=s
        # The confirmation candle predates the order. Its wick alone is not
        # a pending-order cancellation; only final TP or structural invalidation rejects.
        if stop_hit(d,bar,s):
            self.reject("structural_stop_breached_on_confirmation");return
        # A confirmed break beyond a former FTA is not an automatic veto.
        # The final TP must still be unswept; later retest must revalidate FTA.
        if d*(bar.c-targets["target"])>=0:
            self.reject("target_already_reached");return
        entry=e*(1+d*self.slip)
        stop=s*(1-d*self.slip)
        target=targets["target"]*(1-d*self.slip)
        loss=d*(entry-stop)+self.fee*(entry+stop)
        gain=d*(target-entry)-self.fee*(entry+target)
        self.current_audit["net_rr"]=gain/loss if loss>0 else None
        self.current_audit["gross_rr"]=d*(targets["target"]-e)/abs(e-s)
        self.current_audit["stop_distance_pct"]=100*abs(e-s)/e
        self.current_audit["target_distance_pct"]=100*abs(targets["target"]-e)/e
        if loss<=0 or gain<2*loss:self.reject("net_rr_below_two");return
        setup={**idea,**targets,"stop":s,"born":now,"loss_per_btc":loss,"planned_rr":gain/loss}
        self.current_audit["events"].append("setup_accepted")
        if self.model=="IB_M15_market":
            self.pending={**setup,"market_next_open":True,"expires":now+300}
            self.current_audit["events"].append("market_order_scheduled")
        else:
            if d*(bar.c-e)<=0:
                self.reject("entry_not_a_prospective_retest");return
            self.pending={**setup,"expires":now+TTL,"limit_placed_utc":b.utc(now)}
            self.current_audit["events"].append("first_M15_retest_limit_placed")
    def close(self,x,raw,outcome):
        p=self.pos;d=p["d"]
        price=raw*(1-d*self.slip)
        pnl=p["funding"]+p["qty"]*(d*(price-p["entry"])-self.fee*(price+p["entry"]))
        self.equity+=pnl
        self.rows.append({**p,"exit_utc":b.utc(x.t+300),"exit":price,"outcome":outcome,"pnl":pnl,
                          "R":pnl/p["risk"],"equity":self.equity})
        if self.current_audit is not None:self.current_audit["events"].append(outcome)
        self.pos=None
    def on_bar(self,x,now,end,funding,frames,filled):
        if self.pos and x.t in funding:
            rate,mark=funding[x.t]
            self.pos["funding"]-=self.pos["d"]*self.pos["qty"]*rate*mark
        if self.pending:
            p=self.pending;d=p["d"];e=p["entry_limit"]
            if p.get("market_next_open"):
                raw=x.o;entry=raw*(1+d*self.slip)
                stop=p["stop"]*(1-d*self.slip);target=p["target"]*(1-d*self.slip)
                loss=d*(entry-stop)+self.fee*(entry+stop)
                gain=d*(target-entry)-self.fee*(entry+target)
                if d*(raw-p["stop"])<=0 or d*(p["target"]-raw)<=0 or loss<=0 or gain<2*loss:
                    self.reject("market_open_invalid_or_rr_below_two")
                else:
                    qty=math.floor(min(self.equity*.01/loss,self.equity*5/entry)*1000)/1000
                    if qty>0:
                        self.pos={**p,"entry_limit":raw,"model":self.name,"entry":entry,"entry_utc":b.utc(x.t),
                                  "fill_t":x.t,"qty":qty,"risk":qty*loss,"funding":0.,"active_stop":p["stop"],
                                  "be_trigger":None,"planned_rr":gain/loss}
                        self.current_audit["events"].append("market_filled")
                    else:self.reject("quantity_below_step")
                self.pending=None
            touch=x.l<=e<=x.h
            target_reached=hit(d,x,p["target"]);stop=stop_hit(d,x,p["stop"])
            zone=p.get("zone")
            valid=zone is None or (zone in frames[p["poi_tf"]].zones and zone not in filled)
            # On the first touch the local M15 entry zone may become filled;
            # do not retrospectively cancel a fill inside that same candle.
            local=p.get("local_zone")
            if local is not None and local not in frames[p.get("entry_tf",900)].zones:valid=False
            if p.get("market_next_open"):pass
            elif not valid:
                self.reject("pending_poi_invalidated");self.pending=None
            elif x.t>=p["expires"]:
                self.reject("expired_limit");self.pending=None
            elif target_reached or stop:
                self.reject("censored_fill_bar" if touch else "target_before_fill" if target_reached else "stop_before_fill");self.pending=None
            elif not touch and hit(d,x,p["fta"]):
                if not p.get("pre_entry_fta_utc"):
                    p["pre_entry_fta_utc"]=b.utc(now)
                    self.current_audit["events"].append("FTA_before_fill_limit_retained")
            elif touch:
                fill=e*(1+d*self.slip)
                qty=math.floor(min(self.equity*.01/p["loss_per_btc"],self.equity*5/fill)*1000)/1000
                if qty>0:
                    self.pos={**p,"model":self.name,"entry":fill,"entry_utc":b.utc(x.t),"fill_t":x.t,
                              "qty":qty,"risk":qty*p["loss_per_btc"],"funding":0.,"active_stop":p["stop"],"be_trigger":None}
                else:self.reject("quantity_below_step")
                if self.pos and self.current_audit is not None:self.current_audit["events"].append("limit_filled")
                self.pending=None
        if self.pos:
            p=self.pos;d=p["d"];s=p["active_stop"];tp=p["target"]
            # Stop-first on ambiguity; new BE can only apply next candle.
            if d*(x.o-s)<=0:
                self.close(x,x.o,"BE" if p["be_trigger"] and x.o==p["entry_limit"] else "gap_SL")
            elif stop_hit(d,x,s):
                self.close(x,s,"BE" if p["be_trigger"] else "SL")
            elif hit(d,x,tp):
                self.close(x,tp,"TP")
            elif now==end:self.close(x,x.c,"period_end")
        mark=self.equity
        if self.pos:
            p=self.pos;out=x.c*(1-p["d"]*self.slip)
            mark+=p["funding"]+p["qty"]*(p["d"]*(out-p["entry"])-self.fee*(out+p["entry"]))
        self.peak=max(self.peak,mark);self.dd=max(self.dd,1-mark/self.peak)
    def after_close(self,x,now,shifts):
        # No favorable continuation shift and no naked FTA touch may move SL.
        p=self.pos
        if not p or p["be_trigger"] or x.t<p["fill_t"]:return
        d=p["d"]
        if x.t>p["fill_t"] and hit(d,x,p["fta"]):
            p.setdefault("fta_tested_utc",b.utc(now))
        if not p.get("fta_tested_utc"):return
        risk=abs(p["entry_limit"]-p["stop"])
        if risk<=0:return
        distance=max(0,d*(p["fta"]-p["entry_limit"])/risk)
        tf=next((k for k in (900,300) if protection_trigger(d,distance,True,shifts.get(k),k,k in shifts)),None)
        if tf and d*(x.c-p["entry_limit"])>0:
            p.update(active_stop=p["entry_limit"],be_trigger="opposing_M15_shift" if tf==900 else "opposing_M5_shift_near_FTA",
                     be_effective_utc=b.utc(now))
            if self.current_audit is not None:self.current_audit["events"].append(p["be_trigger"])
    def report(self):
        rows=self.rows
        outcomes=Counter(r["outcome"] for r in rows)
        wins=sum(r["pnl"]>0 for r in rows if r["outcome"]!="BE")
        losses=sum(r["pnl"]<=0 for r in rows if r["outcome"]!="BE")
        pos=sum(max(0,r["pnl"]) for r in rows)
        neg=-sum(min(0,r["pnl"]) for r in rows)
        return dict(model=self.model,fib_mode=self.fib_mode,buffer_bps=self.buffer,events=self.events,trades=len(rows),wins=wins,losses=losses,
                    be=outcomes["BE"],win_rate_pct=100*wins/(wins+losses) if wins+losses else None,
                    expectancy_r=sum(r["R"] for r in rows)/len(rows) if rows else None,
                    net_r=sum(r["R"] for r in rows),pnl_usd=self.equity-1000,equity=self.equity,
                    profit_factor=pos/neg if neg else None,drawdown_pct=100*self.dd,
                    outcomes=dict(outcomes),rejections=dict(self.rejects),
                    pending_at_end=int(self.pending is not None),setup_at_end=int(self.setup is not None))

def sweep_matches_head(d,head,sweep,now):
    """A confirmed external sweep must occur within the protecting M15 head."""
    if not sweep or not 0<=now-sweep["close"]<=MAX_AGE:
        return False
    touch_at=sweep["close"]-300
    return (head.t<=touch_at<head.t+900
            and d*(head.px-sweep["level"])<0
            and d*(head.px-sweep["extreme"])<=0)

def run(bars,funding,start,end,fee=.0005,slip=.0002,*,median_filter=True,sweep_context=False):
    if not bars or bars[0].t!=start-30*DAY or bars[-1].t!=end-300 or any(v.t-u.t!=300 for u,v in zip(bars,bars[1:])):
        raise ValueError("archive continuity/warmup")
    frames={tf:b.Frame(tf) for tf in b.FRAMES}
    structures={tf:ProtectedStructure() for tf in b.FRAMES}
    impulses={tf:Impulse(tf) for tf in (900,3600,14400,86400)}
    calendar={k:CalendarStructure(k) for k in ("W1","M1")}
    journal_touches={1:deque(),-1:deque()}
    classification_counts=Counter()
    levels=Levels();filled=set();first_tests={};shift_fresh={};contact_state={};m15_history=deque(maxlen=32)
    touches={1:deque(),-1:deque()}
    accounts=[Account(m,k,fee,slip,mode) for m in MODELS for k in BUFFERS for mode in FIB_MODES]
    accounts.append(Account("QM_H1",3,fee,slip,"journal"))
    count=0;daily=None;bounds=None;excursion={};excursion_at={}
    for x in bars:
        now=x.t+300;eligible=start<=x.t<end
        if eligible:count+=1
        # Wick full-fill retires an imbalance only; OB/Breaker/Rejection
        # use existing timeframe-close invalidation in Frame.close.
        for tf,f in frames.items():
            for z in f.zones:
                if tf>=900 and z.kind in ALLOWED_POI and z.born<=x.t and b.overlap(x,z):
                    first_tests.setdefault((tf,z),now)
                if z.kind in ("FVG","IFVG") and z.born<=x.t and (x.l<=z.lo if z.side==1 else x.h>=z.hi):filled.add(z)
        if eligible:
            for a in accounts:a.on_bar(x,now,end,funding,frames,filled)
        levels.bar(x)
        # A first test is eligible; later distinct contact episodes must
        # exceed the deepest prior test. Wicks count as tests, not just closes.
        for d in (1,-1):
            q=touches[d]
            while q and x.t-q[0][0]>MAX_AGE:q.popleft()
        for d in (1,-1):
            q=journal_touches[d]
            while q and x.t-q[0][0]>86400:q.popleft()
        for tf in (86400,14400,3600):
            for z in frames[tf].zones:
                if z.kind not in ALLOWED_POI or z in filled:continue
                k=(tf,z);d=z.side;depth=-d*(x.l if d==1 else x.h)
                state=contact_state.setdefault(k,{"active":False,"best":None,"prior":None,"episode":None})
                overlap=b.overlap(x,z)
                if not overlap:
                    state["active"]=False
                    continue
                if not state["active"]:
                    state.update(active=True,prior=state["best"],episode=x.t,episode_best=depth)
                else:state["episode_best"]=max(state["episode_best"],depth)
                state["best"]=state["episode_best"] if state["best"] is None else max(state["best"],state["episode_best"])
                deeper=state["prior"] is None or state["episode_best"]>state["prior"]
                if deeper:
                    journal_touches[d].append((x.t,tf,z,state["episode"]))
                if deeper and b.through(d,x.c,(z.lo+z.hi)/2) and d*(x.c-x.o)>0:
                    touches[d].append((x.t,tf,z,state["episode"]))
        if bounds:
            lo,hi=bounds
            for d in (1,-1):
                extreme=x.l if d==1 else x.h
                if (extreme<lo if d==1 else extreme>hi):
                    prior=excursion.get(d)
                    if prior is None or d*(extreme-prior[0])<0:
                        excursion[d]=(extreme,prior[1] if prior else None)
                        excursion_at[d]=x.t
                if d in excursion:
                    hit_zone=next(((tf,z) for tf in (86400,14400,3600) for z in reversed(frames[tf].zones)
                                  if z.kind in ALLOWED_POI and z not in filled and z.side==d and b.overlap(x,z) and d*(x.c-x.o)>0),None)
                    if hit_zone:excursion[d]=(excursion[d][0],hit_zone)
        shifts={};qm=None;m15_closed=None;m15_prev_pivots=[];h1_closed=None;h1_prior=[];h1_event=None
        for tf in b.FRAMES:
            f=frames[tf];bar=f.feed(x)
            if bar is None:continue
            if tf==900:m15_prev_pivots=list(f.pivots)
            if tf==3600:h1_prior=list(f.bars)
            pivot,legacy_event,pattern=f.close(bar,now)
            event=structures[tf].close(bar,now,f.last)
            if tf in impulses:impulses[tf].close(bar,now,event,pivot)
            if eligible:
                if event:classification_counts[f"{tf}:{event['kind']}"]+=1
                if legacy_event:classification_counts[f"{tf}:legacy_shift"]+=1
                if legacy_event and (not event or event["kind"]!="reversal_shift"):
                    classification_counts[f"{tf}:legacy_not_protected_shift"]+=1
            if event and event["kind"]=="reversal_shift":shifts[tf]=event["direction"]
            if tf==900:m15_closed=bar
            if tf==3600:h1_closed=bar;h1_event=event
            if tf==86400:
                for cal in calendar.values():cal.feed_day(bar)
                if daily and bar.h<daily.h and bar.l>daily.l:bounds=(bar.l,bar.h);excursion={};excursion_at={}
                elif bounds and (bar.c<bounds[0] or bar.c>bounds[1]):bounds=None;excursion={};excursion_at={}
                daily=bar
            levels.pivot(pivot,tf)
        filled.intersection_update(z for f in frames.values() for z in f.zones)
        live_keys={(tf,z) for tf,f in frames.items() if tf>=900 for z in f.zones}
        first_tests={k:t for k,t in first_tests.items() if k in live_keys}
        contact_state={k:v for k,v in contact_state.items() if k in live_keys}
        # Preserve event-time state for QM, confirmed after its shift.
        for tf,direction in shifts.items():
            if tf not in (300,900):continue
            f=structures[tf];price=f.shift_close
            zones=[]
            for ztf in (900,3600,14400,86400):
                for z in frames[ztf].zones:
                    first=first_tests.get((ztf,z))
                    if (z.kind in ALLOWED_POI and z not in filled and z.side!=direction
                            and z.born<now and z.lo<=price<=z.hi and (first is None or first>=now)):
                        zones.append(dict(kind=z.kind,tf=ztf,low=z.lo,high=z.hi,
                                          formed_utc=b.utc(z.born),first_test_utc=b.utc(first) if first is not None else None))
            shift_fresh[(tf,now,direction)]=zones
        shift_fresh={k:v for k,v in shift_fresh.items() if now-k[1]<=MAX_AGE}
        if not eligible:
            if m15_closed:m15_history.append(m15_closed)
            continue
        for a in accounts:
            a.after_close(x,now,shifts)
        if now>=end:continue
        ideas={}
        if m15_closed:
            prior=list(m15_history)
            m15_history.append(m15_closed)
        else:prior=[]
        if m15_closed and len(prior)>=5:
            f=frames[900];st=structures[900];bar=m15_closed
            d=1 if bar.c>bar.o else -1
            body=d*(bar.c-bar.o)
            displacement=(body>0 and (not median_filter or body>=median(abs(v.c-v.o) for v in prior[-5:]))
                          and d*(bar.c-(bar.h+bar.l)/2)>0)
            valid=[v for v in touches[d] if v[0]+300<=now and v[2] in frames[v[1]].zones and v[2] not in filled
                   and contact_state.get((v[1],v[2]),{}).get("episode")==v[3]]
            sweep=levels.sweeps[d]
            # Each strategy selects the newest eligible POI, independent of RR.
            # A matching head must actually overlap the selected zone and
            # belong to its reaction episode, not simply occur near any POI.
            def select(kind,mode):
                fn=local_reversal if kind=="qm" else reaction_reversal
                pool=valid if mode!="journal" else [v for v in journal_touches[d] if now-v[0]<=MAX_AGE and v[2] in frames[v[1]].zones and v[2] not in filled and contact_state.get((v[1],v[2]),{}).get("episode")==v[3]]
                candidates=sorted(pool,key=priority if mode=="journal" else lambda v:(v[0],v[1]),reverse=True)
                if sweep_context and sweep and 0<=now-sweep["close"]<=MAX_AGE:
                    candidates.append((sweep["close"]-300,900,None,sweep["close"]-300))
                for touch_at,tf,z,episode in candidates:
                    ev=fn(d,bar,prior,m15_prev_pivots,episode)
                    if ev is None:continue
                    head=ev["head"]
                    hb=next((v for v in prior if v.t==head.t),None)
                    if hb is None or touch_at>=head.t+900:continue
                    if z is not None and not b.overlap(hb,z):continue
                    if z is None and not sweep_matches_head(d,head,sweep,now):continue
                    if not (episode<=head.t+899 and touch_at>=episode):continue
                    lineage=None
                    if mode in ("impulse","journal"):
                        selected=linked_zone(d,head,bar,prior,f.zones,filled,first_tests,now,ALLOWED_POI)
                        if selected is None:continue
                        local,lineage=selected
                    else:
                        local=next((q for q in reversed(f.zones) if q.side==d and q.kind in ALLOWED_POI
                                    and q not in filled and (900,q) not in first_tests and episode<=q.born<=now and now-q.born<=1800),None)
                        if local is None:continue
                    entry=local.hi if d==1 else local.lo
                    contextual_sweep=sweep if sweep and episode-900<=sweep["close"]<=now else None
                    base=dict(d=d,entry_limit=entry,lo=local.lo,hi=local.hi,zone=z,local_zone=local,
                              poi_tf=tf,poi=z.kind if z is not None else "external_sweep",entry_zone=local.kind,poi_touch_utc=b.utc(touch_at),
                              poi_episode_utc=b.utc(episode),shift_utc=b.utc(now),shift_price=bar.c,shift_time=now,
                              broken_pivot=ev["pivot"].px,displacement_body=body,
                              structure_kind=ev["kind"],local_head=head._asdict(),
                              external_event=st.latest["kind"] if st.latest else "no_new_event",
                              external_trend=st.trend,protected_swing=st.protected._asdict() if st.protected else None,
                              htf_bias={str(k):structures[k].trend for k in (3600,14400,86400)},
                              context_sweep=contextual_sweep,setup_utc=b.utc(now),
                              session_context=active_sessions(now))
                    if lineage is not None:base["impulse_zone_lineage"]=lineage
                    return base,ev,episode
                return None
            for mode in FIB_MODES:
                if displacement:
                    q=select("qm",mode)
                    if q:
                        base,ev,episode=q;head=ev["head"]
                        ideas[("QM_M15",mode)]={**base,"anchor":head.px,"anchor_kind":"confirmed_M15_QM_head",
                                         "anchor_at":b.utc(head.t),
                                         "qm_pivots":[ev[k]._asdict() for k in ("shoulder","pivot","head")]}
                        classification_counts[f"900:local_qm_context:{mode}"]+=1
                    of=select("of",mode)
                    if of and (structures[3600].trend==d if mode!="journal" else structures[14400].trend==d):
                        base,ev,episode=of;head=ev["head"];local=base["local_zone"]
                        edge=local.lo if d==1 else local.hi
                        relevant=d*(head.px-edge)<=0
                        anchor=head.px if relevant else edge
                        classification_counts[f"900:local_of_context:{mode}"]+=1
                        for name,tf_mode in (("M5",300),("M15",900),("H1",3600),("H4",14400)):
                            if mode=="journal" and name=="H1":continue # independent H1 route below
                            cf=structures[tf_mode];when=cf.shift_time
                            if tf_mode==300 and not (cf.trend==d and when is not None and episode<=when<=now):continue
                            if tf_mode>900 and not (cf.trend==d and when is not None and episode<=when<=now):continue
                            idea={**base,"anchor":anchor,"anchor_kind":"protecting_M15_swing" if relevant else "M15_entry_zone_invalidation",
                                  "anchor_at":b.utc(head.t if relevant else local.born),"confirmation_tf":tf_mode}
                            ideas[(f"OF_{name}_base",mode)]=dict(idea)
                            reaction=[v for v in prior[-12:]+[bar] if episode<=v.t+900<=now]
                            weak=any(v.v>0 and d*(2*v.buy-v.v)/v.v<=-.10 and d*(v.c-(v.h+v.l)/2)>0 for v in reaction)
                            if weak:ideas[(f"OF_{name}_weak",mode)]=dict(idea)
            # IB: local reaction shift after the recorded deviation, before
            # market entry. Original range boundary and stop extreme remain.
            if bounds and d in excursion:
                lo,hi=bounds;extreme,hit_zone=excursion[d]
                if hit_zone and lo<bar.c<hi:
                    tf,z=hit_zone
                    ev=reaction_reversal(d,bar,prior,m15_prev_pivots,excursion_at[d])
                    if (ev and z in frames[tf].zones and z not in filled and
                        (ev["head"].px<lo if d==1 else ev["head"].px>hi)):
                        ib_idea=dict(d=d,anchor=extreme,anchor_kind="IB_deviation_extreme",entry_limit=bar.c,
                            lo=bar.c,hi=bar.c,zone=z,poi_tf=tf,poi=z.kind,range_low=lo,range_high=hi,
                            fixed_target=(hi if d==1 else lo,"opposite_IB_boundary"),broken_pivot=ev["pivot"].px,
                            local_head=ev["head"]._asdict(),structure_kind=ev["kind"],
                            external_event=st.latest["kind"] if st.latest else "no_new_event",
                            htf_bias={str(k):structures[k].trend for k in (3600,14400,86400)},
                            shift_price=bar.c,shift_time=now,setup_utc=b.utc(now))
                        for mode in FIB_MODES:ideas[("IB_M15_market",mode)]=dict(ib_idea)
                        classification_counts["900:local_ib_context"]+=1
                        excursion.pop(d,None);excursion_at.pop(d,None)
        # Independent H1 external reversal: no M15 or M5 shift prerequisite.
        # Parent H4/D1 POI must overlap its causally confirmed protecting head.
        if h1_closed and h1_event and h1_event["kind"]=="reversal_shift":
            hd=h1_event["direction"];head=h1_event["protected"]
            hb=next((v for v in h1_prior if v.t==head.t),None)
            if hb is not None:
                pool=[v for v in journal_touches[hd] if v[1]>=14400 and v[2] in frames[v[1]].zones
                      and v[2] not in filled and v[3]<=head.t+3599 and head.t<=v[0]<head.t+3600
                      and b.overlap(hb,v[2])]
                for touch_at,tf,z,episode in sorted(pool,key=priority,reverse=True):
                    selected=linked_zone(hd,head,h1_closed,h1_prior,frames[3600].zones,filled,first_tests,now,ALLOWED_POI,tf=3600)
                    if selected is None:continue
                    local,lineage=selected
                    e=local.hi if hd==1 else local.lo
                    base=dict(d=hd,entry_limit=e,lo=local.lo,hi=local.hi,zone=z,local_zone=local,
                        entry_tf=3600,confirmation_tf=3600,poi_tf=tf,poi=z.kind,entry_zone=local.kind,
                        poi_touch_utc=b.utc(touch_at),poi_episode_utc=b.utc(episode),
                        anchor=head.px,anchor_kind="confirmed_H1_protected_swing",anchor_at=b.utc(head.t),
                        local_head=head._asdict(),structure_kind="H1_protected_reversal",
                        shift_price=h1_closed.c,shift_time=now,shift_utc=b.utc(now),setup_utc=b.utc(now),
                        broken_pivot=h1_event["pivot"].px,impulse_zone_lineage=lineage,
                        session_context=active_sessions(now),htf_bias={str(k):structures[k].trend for k in (3600,14400,86400)})
                    # A QM requires a swept prior shoulder; do not relabel all H1 shifts as QM.
                    older=[p for p in frames[3600].pivots if p.side==-hd and p.t<head.t]
                    if older and hd*(head.px-older[-1].px)<0:
                        ideas[("QM_H1","journal")]=dict(base)
                    if structures[14400].trend==hd:
                        ideas[("OF_H1_base","journal")]=dict(base)
                        if any(v.v>0 and hd*(2*v.buy-v.v)/v.v<=-.10 and hd*(v.c-(v.h+v.l)/2)>0 for v in h1_prior if v.t>=head.t):
                            ideas[("OF_H1_weak","journal")]=dict(base)
                    break
        for (model,mode),idea in ideas.items():
            idea["impulse_context"]=impulse_context(impulses,idea,now)
            if mode=="journal":idea["journal_context"]=journal_context(idea,frames,structures,impulses,calendar,levels,now)
            # Local shifts are evaluated at their own close. No future
            # freshness state is used; external event snapshots not required.
            targets,reason=structural_targets(idea["d"],idea["entry_limit"],frames,levels,filled,
                shift_price=idea["shift_price"],shift_time=idea["shift_time"],first_tests=first_tests,
                fixed_target=idea.get("fixed_target"),context_sweep=idea.get("context_sweep"),
                major_target_context=major_objective(idea["d"],idea["entry_limit"],impulses,structures,levels,now))
            if reason=="shift_inside_active_fta":reason="shift_inside_fresh_fta"
            for a in accounts:
                if a.model!=model or a.fib_mode!=mode or not a.idle():continue
                if mode=="journal" and idea["journal_context"]["compression_proxy"]:
                    a.events+=1;a.audit_idea(idea,targets,now);a.reject("compression_proxy_behind_stop");continue
                if reason:a.events+=1;a.audit_idea(idea,targets,now);a.reject(reason)
                else:a.propose(idea,targets,now,h1_closed if mode=="journal" and idea.get("entry_tf")==3600 else x)
    if count!=(end-start)//300:raise ValueError("evaluation coverage")
    for a in accounts:a.structure_counts=dict(classification_counts)
    return accounts

def self_test():
    test_protected_structure()
    test_local_shift()
    test_impulse()
    test_journal()
    from types import SimpleNamespace
    f={tf:SimpleNamespace(last={},zones=[]) for tf in b.FRAMES}
    lv=Levels();lv.add(1,102,"internal",False);lv.add(1,106,"external",True);lv.add(1,110,"external2",True)
    result,err=structural_targets(1,100,f,lv,set())
    assert err is None and result["fta"]==102 and result["target"]==106
    a=Account("QM_M15",3,.0005,.0002)
    idea=dict(d=1,entry_limit=100,anchor=99,lo=100,hi=100,zone=None,poi_tf=900)
    a.propose(idea,result,300,b.Bar(0,100,101,99.5,100.5,1,0))
    assert a.pending and not a.setup and a.pending["stop"]<99
    assert a.pending["limit_placed_utc"]==b.utc(300)
    a.on_bar(b.Bar(300,100.5,101,99.9,100.2,1,0),600,3600,{},f,set())
    assert a.pos and a.pos["risk"]<=10+1e-8
    a.on_bar(b.Bar(600,100.2,102.2,99.8,101.5,1,0),900,3600,{},f,set())
    a.after_close(b.Bar(600,100.2,102.2,99.8,101.5,1,0),900,{300:1})
    assert a.pos["active_stop"]<99 and a.pos.get("fta_tested_utc")
    a.after_close(b.Bar(900,101.5,102,100.8,101,1,0),1200,{300:-1})
    assert a.pos["active_stop"]<99  # FTA far from entry: M5 not enough.
    a.after_close(b.Bar(1200,101.5,102,100.8,101,1,0),1500,{900:-1})
    assert a.pos["active_stop"]==100 and a.pos["be_trigger"]=="opposing_M15_shift"
    a.on_bar(b.Bar(1500,101,101.2,99.9,100,1,0),1800,3600,{},f,set())
    assert a.rows[-1]["outcome"]=="BE" and a.rows[-1]["pnl"]<0
    a=Account("QM_M15",3,.0005,.0002)
    a.propose(idea,result,300,b.Bar(0,100,101,99.5,100.5,1,0))
    a.on_bar(b.Bar(300,101,102.1,100.5,101.8,1,0),600,3600,{},f,set())
    assert a.pending and not a.pos
    assert a.pending["pre_entry_fta_utc"]==b.utc(600)
    a.on_bar(b.Bar(600,101,101.2,99.9,100.2,1,0),900,3600,{},f,set())
    assert a.pos and a.pos["active_stop"]<99 and not a.pos.get("fta_tested_utc")
    # TP before fill invalidates; FTA on confirmation does not.
    a=Account("QM_M15",3,.0005,.0002)
    a.propose(idea,result,300,b.Bar(0,100,103,99.5,102.2,1,0))
    assert a.pending
    a.on_bar(b.Bar(300,103,106.1,102,105,1,0),600,3600,{},f,set())
    assert not a.pending and not a.pos and a.rejects["target_before_fill"]==1
    # Mirror SHORT: a simple FTA test preserves the order.
    short={**idea,"d":-1,"anchor":101}
    short_targets={**result,"target":94,"fta":98}
    a=Account("QM_M15",3,.0005,.0002)
    a.propose(short,short_targets,300,b.Bar(0,100,100.5,99,99.5,1,0))
    assert a.pending
    a.on_bar(b.Bar(300,99,99.5,97.9,98.2,1,0),600,3600,{},f,set())
    assert a.pending and not a.pos
    a.on_bar(b.Bar(600,98.2,100.1,98,99.8,1,0),900,3600,{},f,set())
    assert a.pos and a.pos["active_stop"]>101
    a=Account("QM_M15",3,.0005,.0002)
    a.propose(short,short_targets,300,b.Bar(0,100,100.5,99,99.5,1,0))
    a.on_bar(b.Bar(300,98,99,93.9,95,1,0),600,3600,{},f,set())
    assert not a.pending and a.rejects["target_before_fill"]==1
    # Freshness and contextual TP are independent of desired RR.
    z=b.Zone("FVG",-1,99,101,0);f[3600].zones=[z]
    result,err=structural_targets(1,100,f,lv,set(),first_tests={(3600,z):100})
    assert err is None
    result,err=structural_targets(1,100,f,lv,set())
    assert err=="limit_inside_active_opposing_zone"
    f[3600].zones=[]
    result,err=structural_targets(1,100,f,lv,set(),context_sweep={"opposite_session_level":(110,"external2")})
    assert err is None and result["target"]==110 and result["fta"]==102
    # V19: explicit causal objective; no automatic farther-target selection.
    for direction in (1,-1):
        v=Levels(); near=100+2*direction; far=100+6*direction
        v.add(direction,near,"swing 60m",True)
        label="PDH" if direction==1 else "PDL"
        v.add(direction,far,label,True)
        obj={"direction":direction,"objective":(far,label)}
        result,err=structural_targets(direction,100,f,v,set(),major_target_context=obj)
        assert err is None and result["target"]==far and result["fta"]==near
        for invalid in (None,{"direction":-direction,"objective":(far,label)},{"direction":direction,"objective":(far+direction,label)}):
            result,err=structural_targets(direction,100,f,v,set(),major_target_context=invalid)
            assert err is None and result["target"]==near
        result,err=structural_targets(direction,100,f,v,set(),fixed_target=(near,"IB"),major_target_context=obj)
        assert err is None and result["target"]==near
        result,err=structural_targets(direction,100,f,v,set(),context_sweep={"opposite_session_level":(near,"swing 60m")},major_target_context=obj)
        assert err is None and result["target"]==near
    # V19 integration input: aligned confirmed correction, live tip only.
    for d in (1,-1):
        tip=100+6*d
        leg=dict(d=d,phase="correction",extreme=tip,sweep_at=None)
        legs={tf:SimpleNamespace(at=lambda now:dict(leg)) for tf in (86400,14400)}
        st={tf:SimpleNamespace(trend=d) for tf in legs}
        lv2=Levels();lv2.add(d,tip,"swing 240m",True)
        obj=major_objective(d,100,legs,st,lv2,1000)
        assert obj["objective"]==(tip,"swing 240m")
        lv2.add(d,100+2*d,"swing 60m",True)
        result,err=structural_targets(d,100,f,lv2,set(),major_target_context=obj)
        assert err is None and result["target"]==tip and result["fta"]==100+2*d
        leg["sweep_at"]=999
        assert major_objective(d,100,legs,st,lv2,1000) is None
        leg["sweep_at"]=None;lv2.live.remove((d,tip,"swing 240m",True))
        assert major_objective(d,100,legs,st,lv2,1000) is None
    # Near-FTA M5 opposing shift only after reaction.
    a=Account("QM_M15",3,.0005,.0002)
    a.pos=dict(d=1,entry_limit=100,stop=99,active_stop=99,fta=100.4,fill_t=0,be_trigger=None)
    a.after_close(b.Bar(300,100.2,100.3,100.1,100.2,1,0),600,{300:-1})
    assert a.pos["active_stop"]==99
    a.after_close(b.Bar(600,100.2,100.5,100.1,100.2,1,0),900,{300:1})
    assert a.pos["active_stop"]==99
    a.after_close(b.Bar(900,100.3,100.4,100.1,100.2,1,0),1200,{300:-1})
    assert a.pos["active_stop"]==100

def main():
    self_test()
    configured=json.loads(Path(__file__).with_name("config.json").read_text())["models"]
    assert tuple(configured)==MODELS and len(MODELS)==10
    bars,pins=verified_bars(START,END,Path(".research-cache"))
    start,end=stamp(START),stamp(END)
    funding=verified_funding(start,end)
    cut=start+int((end-start)//DAY*.75)*DAY
    def window(lo,hi,fee=.0005,slip=.0002,*,median_filter=True,sweep_context=False):
        sample=[x for x in bars if lo-30*DAY<=x.t<hi]
        return run(sample,funding,lo,hi,fee,slip,median_filter=median_filter,sweep_context=sweep_context)
    full=window(start,end)
    train=window(start,cut)
    test=window(cut,end)
    stress=window(start,end,.0007,.0003)
    ablation_full=window(start,end,sweep_context=True)
    ablation_train=window(start,cut,sweep_context=True)
    ablation_holdout=window(cut,end,sweep_context=True)
    ablation_stress=window(start,end,.0007,.0003,sweep_context=True)
    train_stats={a.name:a.report() for a in train}
    holdout_stats={a.name:a.report() for a in test}
    selected={}
    for mode in FIB_MODES:
        for m in MODELS:
            eligible=[a for a in train if a.model==m and a.fib_mode==mode and a.report()["trades"]>=5]
            best=max(eligible,key=lambda a:a.report()["expectancy_r"],default=None)
            selected[m+"_"+mode]={"chosen_before_holdout":best.name if best else None,"holdout":holdout_stats[best.name] if best else None}
    tp_diagnostics={}
    for a in full:
        rejected=[x for x in a.audit if "net_rr_below_two" in x["events"]]
        counts=Counter(x["targets"]["target_kind"] for x in rejected)
        eligible_htf=0
        # Diagnostic only: first major known liquidity level, not chosen
        # according to its RR and never used to change an actual trade.
        for x in rejected:
            idea=x["idea"];d=idea["d"];e=idea["entry_limit"];s=x["initial_sl"]
            if idea.get("fixed_target"):continue
            major=next((v for v in x["targets"]["target_ladder"] if v["kind"] in ("PDH","PDL","PMH","PML","swing 240m","swing 1440m")),None)
            if major:
                en=e*(1+d*a.slip);st=s*(1-d*a.slip);tp=major["price"]*(1-d*a.slip)
                loss=d*(en-st)+a.fee*(en+st);gain=d*(tp-en)-a.fee*(en+tp)
                if loss>0:
                    x["diagnostic_major_target"]={**major,"net_rr":gain/loss,"not_traded":True}
                    eligible_htf+=int(gain>=2*loss)
        tp_diagnostics[a.name]={"rr_rejections":len(rejected),"gross_ge_2_net_below_2":sum(x.get("gross_rr",0)>=2 for x in rejected),
                                "first_major_liquidity_net_ge_2_diagnostic_only":eligible_htf,
                                "target_types":dict(counts),"examples":rejected[:2]}
    report={"journal_context_hypotheses":["higher parent POI priority","raw POI contact without M5 reaction prerequisite","H4 continuation bias","independent H1 confirmation","closed weekly/monthly context","compression proxy rejection"],"journal_examples_verified":False,"fibonacci_modes":list(FIB_MODES),"structure_classification_counts":full[0].structure_counts,"tp_diagnostics":tp_diagnostics,"classification":"historical_research_only","instrument":"Binance USD-M BTCUSDT",
            "period_utc":[b.utc(start),b.utc(end)],"evaluation_m5":(end-start)//300,
            "warmup_days":30,"archive_sha256":pins,"funding_settlements":len(funding),
            "initial_usd":1000,"risk_fraction":.01,"leverage_cap":5,"min_net_rr":2,
            "fee_bps_per_side":5,"slippage_bps_per_side":2,"buffer_bps":BUFFERS,
            "train_cut_utc":b.utc(cut),"full":{a.name:a.report() for a in full},
            "train":train_stats,"holdout":holdout_stats,"selected":selected,
            "stress_fee7_slip3":{a.name:a.report() for a in stress},
            "limitations":["OHLC-derived structural proxies; not live OKX replay or full CVD",
                           "nearest external target beyond confirmed M15 pivot; no RR-based target skipping",
                           "session windows Asia 02-08 Warsaw, London 08-10 London, NY 08-11 New York",
                           "v9 separates POI-local M15 reaction reversal from protected external structure. QM requires swept head and first neckline close; OF requires a local neckline and later POI-contact head, without mandatory shoulder sweep. External structure is retained for HTF and BE; no arbitrary internal break qualifies.",
                           "first prospective limit on fresh M15 POI immediately after confirmed local M15 shift; expiry three hours; M5 auxiliary only for OF M5 variants and execution",
                           "BE only after FTA test plus opposite closed M15 shift or opposite M5 shift within 0.5R of entry; never after FTA alone or favorable continuation",
                           "fixed 3bp buffer; OB wick touch is not FVG full-fill; structural audit includes rejected setups",
                           "BB excluded from POI and FTA; shift CLOSE in a pre-existing active opposing zone blocks, overlapping limit waits for new setup",
                           "FTA selected at order placement; frozen TP and SL; pre-entry FTA touch retains the pending limit; final TP before fill invalidates; post-fill FTA touch alone never moves BE",
                           "fresh FTA only: first M5 wick overlap after confirmed creation retires zone from future FTA selection; first contact at shift retains veto, event-time snapshot prevents QM hindsight; entry POI unchanged",
                           "ten model labels retained; all OF now require M15 shift, M5 auxiliary variant and H1/H4 contextual variants; weak uses pre-entry M15 taker delta proxy; IB market unchanged",
                           "v11 control unchanged from v10; impulse mode selects a still-fresh M15 zone whose creation source belongs to the confirmed head-to-neckline impulse; nearest prospective edge, no RR selection. IB unchanged. Fibonacci only after structurally confirmed impulse endpoint; no ratios used to identify impulse or direction. Context snapshots are descriptive only, no mandatory filter. HTF structure, POI touch requirements, sessions, SL/TP and pending/BE policies retained.",
                           "POI repeated contact episode must be deeper; displacement proxy median last five M15 bodies and directional outer half close; context session opposite unswept boundary else v5 nearest external fallback; session windows recorded not hard entry gate"]}
    report["v18_sweep_context"]={"single_change":"allow confirmed external sweep as alternative to parent POI; preserve V14 median filter and entry rules","full":{a.name:a.report() for a in ablation_full},"train":{a.name:a.report() for a in ablation_train},"holdout":{a.name:a.report() for a in ablation_holdout},"stress":{a.name:a.report() for a in ablation_stress}}
    previous=Path("research/risk-results/summary.json")
    pointer=Path("research/risk-results/latest.json")
    if previous.exists() and pointer.exists() and json.loads(pointer.read_text()).get("run_id")=="46178053172":
        old=json.loads(previous.read_text())
        report["comparison_v10"]={k:{"trades_before":old["full"][k]["trades"],"trades_after":v["trades"],
                                    "pnl_usd_before":old["full"][k]["pnl_usd"],"pnl_usd_after":v["pnl_usd"]}
                                 for k,v in report["full"].items() if k in old["full"]}
        # Exact control parity for all replay windows; fail on inadvertent changes.
        for window_key in ("full","train","holdout","stress_fee7_slip3"):
            for k,v in report[window_key].items():
                if v["fib_mode"]!="control":continue
                for field in ("trades","outcomes","pnl_usd","net_r","rejections"):
                    assert v[field]==old[window_key][k][field], (window_key,k,field,v[field],old[window_key][k][field])
        report["v10_control_parity"]="exact"
    out=Path("risk-profile-output");out.mkdir(exist_ok=True)
    (out/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    (out/"v18-sweep-trades.json").write_text(json.dumps({a.name:a.rows for a in ablation_full},indent=2,allow_nan=False)+"\n")
    (out/"trades.json").write_text(json.dumps({a.name:a.rows for a in full},indent=2,allow_nan=False)+"\n")
    (out/"structural-audit.json").write_text(json.dumps({a.name:a.audit for a in full},indent=2,allow_nan=False)+"\n")
    print("RISK_PROFILE_RESULT",json.dumps({k:v for k,v in report.items() if k not in ("archive_sha256",)},separators=(",",":")),flush=True)

if __name__=="__main__":main()
