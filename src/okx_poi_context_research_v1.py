"""Research #11: provenance of ordinary OB/FVG, not geometry alone.
Risk/FTA geometry, IFVG rules, costs and execution remain the #9 control.
"""
import bisect
import datetime as dt
from src.okx_entry_evidence_gate_v1 import confirmed_pivots, prior_poi_zones as raw_gaps
from src.okx_m15_structural_gate import ob_zones as raw_ob
from src.okx_fvg_width_research_v1 import allowed

TF={900:"15m",3600:"1h",14400:"4h",86400:"1d"}

def directional_break(bars,step,first,last,direction):
    """First body close beyond an already confirmed, not previously broken swing.
    A wick or three-candle high/low alone is not confirmation.
    """
    up=direction=="long"
    pivots=confirmed_pivots(bars,step,direction,last+step)
    for i,b in enumerate(bars):
        if not first<=b["t"]<=last or i==0:continue
        if not (b["c"]>b["o"] if up else b["c"]<b["o"]):continue
        for p in reversed(pivots):
            level=p["level"]
            if p["confirmed_at"]>b["t"]:continue
            if not (bars[i-1]["c"]<=level<b["c"] if up else bars[i-1]["c"]>=level>b["c"]):continue
            if any((v["c"]>level if up else v["c"]<level) for v in bars[:i] if v["t"]>p["pivot_at"]):continue
            return {"level":level,"pivot_open":p["pivot_at"],"break_open":b["t"],"break_close":b["t"]+step}
    return None

def pivot_sweep(bars,step,start,before,direction):
    """Reclaim of a previously confirmed, unswept swing before the break."""
    short=direction=="short";key="h" if short else "l"
    pivots=confirmed_pivots(bars,step,"long" if short else "short",before)
    for i,b in enumerate(bars):
        if not start<=b["t"]<before:continue
        for p in reversed(pivots):
            level=p["level"]
            if p["confirmed_at"]>b["t"]:continue
            if not (b["h"]>level>b["c"] if short else b["l"]<level<b["c"]):continue
            if any((v[key]>=level if short else v[key]<=level) for v in bars[:i] if v["t"]>=p["pivot_at"]+step):continue
            if any((v[key]>b[key] if short else v[key]<b[key]) for v in bars[i+1:] if v["t"]<=before):continue
            return {"type":"pivot_sweep","level":level,"sweep_open":b["t"],"pivot_open":p["pivot_at"]}
    return None

def window(zone,step):
    formed=zone["formed"]
    if zone["kind"]=="OB":return formed,formed+step
    if zone["kind"]=="FVG":return formed-2*step,formed
    raise ValueError("not ordinary POI")

def valid_geometry(bars,zone,step):
    first,last=window(zone,step)
    seq=[b for b in bars if first<=b["t"]<=last]
    up=zone["direction"]=="long"
    if zone["kind"]=="OB":
        if len(seq)!=2:return False
        a,b=seq
        return (a["c"]<a["o"] if up else a["c"]>a["o"]) and (b["c"]>b["o"] if up else b["c"]<b["o"])
    if len(seq)!=3:return False
    a,b,c=seq
    return (c["l"]>a["h"] and b["c"]>max(a["h"],b["o"])) if up else (c["h"]<a["l"] and b["c"]<min(a["l"],b["o"]))

class FormationPolicy:
    def __init__(self,history):
        self.history=history
        self.idx={tf:[b["t"] for b in bars] for tf,bars in history.items()}
        self.cache={}
        self.level_cache={}
        self.zone_cache={}
    def interval(self,step,start,close,limit=None):
        tf=TF[step];ix=self.idx[tf]
        l=bisect.bisect_left(ix,start);r=bisect.bisect_right(ix,close-step)
        if limit is not None:l=max(l,r-limit)
        return self.history[tf][l:r]
    def prefix(self,step,close):
        return self.interval(step,0,close,299)
    def key_levels(self,at):
        # UTC daily candles; previous completed day/week/calendar month only.
        date=dt.datetime.fromtimestamp(at,dt.timezone.utc).date()
        if date in self.level_cache:return self.level_cache[date]
        midnight=lambda d:int(dt.datetime.combine(d,dt.time(),tzinfo=dt.timezone.utc).timestamp())
        monday=date-dt.timedelta(days=date.weekday())
        month=date.replace(day=1);previous=(month-dt.timedelta(days=1)).replace(day=1)
        periods=[("PD",date-dt.timedelta(days=1),date),("PW",monday-dt.timedelta(days=7),monday),("PM",previous,month)]
        out=[]
        for label,a,b in periods:
            start,end=midnight(a),midnight(b)
            seq=self.interval(86400,start,end)
            if len(seq)!=(end-start)//86400 or not seq or seq[0]["t"]!=start:continue
            out.extend([(label+"H",max(v["h"] for v in seq),end,"h"),(label+"L",min(v["l"] for v in seq),end,"l")])
        self.level_cache[date]=out
        return out
    def key_sweep(self,bars,step,start,before,direction):
        short=direction=="short";key="h" if short else "l"
        for b in bars:
            if not start<=b["t"]<before:continue
            for name,level,available,side in self.key_levels(b["t"]):
                if side!=key or available>b["t"]:continue
                if not (b["h"]>level>b["c"] if short else b["l"]<level<b["c"]):continue
                prior=self.interval(step,available,b["t"])
                if len(prior)!=(b["t"]-available)//step:continue
                if any((v[key]>=level if short else v[key]<=level) for v in prior):continue
                if any((v[key]>b[key] if short else v[key]<b[key]) for v in bars if b["t"]<v["t"]<=before):continue
                return {"type":"key_level_sweep","name":name,"level":level,"available_at":available,"sweep_open":b["t"]}
        return None
    def valid_contact(self,zone,upper,lower,contact,break_close):
        # Use complete lower candles, falling back only to closed aligned HTF bars.
        start=zone["available_at"];end=break_close
        if start>contact or contact+lower>end:return False
        fine={b["t"]:b for b in self.interval(lower,start,end)}
        coarse={b["t"]:b for b in self.interval(upper,start,end)}
        t=start;seq=[]
        while t<end:
            if t in fine:step=lower;b=fine[t]
            elif t in coarse and t+upper<=contact:step=upper;b=coarse[t]
            else:return False
            seq.append((step,b));t+=step
        up=zone["direction"]=="long";lo=zone["low"];hi=zone["high"]
        if any((b["c"]<lo if up else b["c"]>hi) for _,b in seq):return False
        if zone["kind"]!="FVG":return True
        # FVG: first visit or strictly deeper than every previous distinct visit.
        episodes=[];active=None
        for step,b in seq:
            extreme=b["l"] if up else b["h"]
            if (extreme<=lo if up else extreme>=hi):return False
            if b["t"]>contact:continue
            if b["l"]<=hi and b["h"]>=lo:
                if active is None:
                    active={"start":b["t"],"end":b["t"]+step,"extreme":extreme};episodes.append(active)
                else:
                    active["end"]=b["t"]+step
                    active["extreme"]=(min if up else max)(active["extreme"],extreme)
            else:active=None
        if not episodes or episodes[-1]["end"]<=contact:return False
        current=episodes[-1]["extreme"];prior=[x["extreme"] for x in episodes[:-1]]
        return not prior or (current<min(prior) if up else current>max(prior))
    def higher_zones(self,step,at,direction):
        key=(step,at//step,direction)
        if key not in self.zone_cache:
            bars=self.prefix(step,at)
            self.zone_cache[key]=raw_gaps(bars,step,at,direction)+raw_ob(bars,step,at,direction)
        return self.zone_cache[key]
    def higher_support(self,bars,step,start,break_open,direction):
        for b in reversed(bars):
            if not start<=b["t"]<break_open:continue
            for higher in sorted(TF):
                if higher<=step:continue
                for z in self.higher_zones(higher,b["t"],direction):
                    if not allowed(z,higher) or b["l"]>z["high"] or b["h"]<z["low"]:continue
                    if not self.qualify(z,higher):continue
                    if not self.valid_contact(z,higher,step,b["t"],break_open+step):continue
                    return {"type":"qualified_higher_poi","tf":TF[higher],"kind":z["kind"],"low":z["low"],"high":z["high"],"formed":z["formed"],"available_at":z["available_at"],"contact_open":b["t"]}
        return None
    def qualify(self,zone,step):
        if not allowed(zone,step):return None
        if zone["kind"]=="IFVG":return {"type":"confirmed_inversion_unchanged"}
        key=(step,zone["kind"],zone["direction"],zone["formed"],zone["available_at"],zone["low"],zone["high"])
        if key in self.cache:return self.cache[key]
        first,last=window(zone,step);close=last+step
        bars=self.prefix(step,close);direction=zone["direction"]
        evidence=None
        if zone["available_at"]==close and valid_geometry(bars,zone,step):
            # OB displacement must break the confirmed swing; FVG may be
            # confirmed on the next candle, but not without a body break.
            event=directional_break(bars,step,first+step,last,direction)
            if event:
                start=first-2*step;at=event["break_open"]
                support=pivot_sweep(bars,step,start,at,direction) or self.key_sweep(bars,step,start,at,direction) or self.higher_support(bars,step,start,at,direction)
                if support:evidence={"type":"causal_formation","support":support,"structure_break":event}
        self.cache[key]=evidence
        return evidence
    def origin_gaps(self,bars,step,head,direction):
        zones=raw_gaps(bars,step,head,direction)
        return [dict(z,**({"formation_evidence":self.qualify(z,step)} if step>900 else {})) for z in zones if allowed(z,step) and (step==900 or self.qualify(z,step))]
    def origin_obs(self,bars,step,head,direction):
        zones=raw_ob(bars,step,head,direction)
        return [dict(z,**({"formation_evidence":self.qualify(z,step)} if step>900 else {})) for z in zones if step==900 or self.qualify(z,step)]
    def local_evidence(self,plan,q):
        if plan["poi_kind"]=="IFVG":return {"type":"confirmed_inversion_unchanged"}
        z={"kind":plan["poi_kind"],"direction":plan["direction"],"formed":plan["poi_formed"],"available_at":plan["poi_available_at"],"low":plan["poi_low"],"high":plan["poi_high"]}
        first,last=window(z,900)
        shift=q["shift_close"];head=q["head_open"]
        bars=self.prefix(900,z["available_at"])
        # Not a fresh standalone sweep requirement when the formation is
        # part of the actual confirmed displacement of a validated setup.
        if head<=first and first+900<=shift-900<=last and valid_geometry(bars,z,900):
            return {"type":"linked_confirmed_m15_shift","shift_close":shift,"head_open":head,"neckline":q["neckline"],"model":plan["model"]}
        return self.qualify(z,900)
