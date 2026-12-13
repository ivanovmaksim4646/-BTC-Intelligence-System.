"""TDA evidence adapter; historical research only, no order admission.
Aggressive route is an explicit hypothesis, not a fully source-validated rule.
"""
from bisect import bisect_right
from src.okx_tda23_inside_context import aggregate, patterns
from src.okx_tda23_range_evidence import structure, fib_range, range_state, deviation_evidence
from src.okx_m15_structural_gate import qm_shifts
from src.okx_entry_evidence_gate_v1 import prior_poi_zones, fvg_test_depth
from src.okx_m15_structural_gate import ob_zones
from src.okx_tda_v19 import qualified_ob
from src.okx_tda20_recognition import nearest_barriers

DAY=86400
STEPS={"1w":604800,"1d":DAY,"4h":14400,"1h":3600,"15m":900,"5m":300}
GROUPS={"HTF":("1w","1d"),"MTF":("4h","1h"),"LTF":("15m","5m")}

def current_shift(bars, close, direction, extreme_open):
    """Reuse the frozen working detector, not a new pivot rule."""
    seq=[b for b in bars if b["t"]+900<=close][-299:]
    q=next((x for x in qm_shifts(seq) if x["shift_close"]==close
            and x["direction"]==direction and x["head_open"]==extreme_open),None)
    if q is None:
        return None
    return dict(direction=direction,touch_at=q["head_open"],extreme=q["head"],
                shift_close=q["shift_close"],swing_level=q["neckline"],
                shift_price=seq[-1]["c"],detector="frozen_qm_shifts")

def aggressive(bounds, phase, shift, entry, poi, touch_bar, at):
    """Experimental outside-range reversal after pre-existing external POI.
    Require evidence independent of the range itself. No order or fill.
    """
    if phase.get("phase")!="excursion" or not shift:
        return {"eligible":False,"reason":"no_confirmed_outside_shift"}
    d=shift["direction"];long=d=="long";edge=bounds["low"] if long else bounds["high"]
    outside=lambda x:x<edge if long else x>edge
    if d!=phase["direction"] or not (phase["extreme_open"]==shift["touch_at"]
        and shift["extreme"]==phase["extreme"] and shift["touch_at"]<shift["shift_close"]<=at):
        return {"eligible":False,"reason":"shift_not_from_excursion_extreme"}
    if not outside(entry) or not outside(shift["shift_price"]):
        return {"eligible":False,"reason":"outside_entry_or_shift_missing"}
    if not poi or not touch_bar or poi.get("direction")!=d or poi.get("state")!="active":
        return {"eligible":False,"reason":"external_poi_unverified"}
    if poi["available_at"]>phase["sweep_open"]:
        return {"eligible":False,"reason":"poi_not_known_before_deviation"}
    if not outside(poi["high"] if long else poi["low"]):
        return {"eligible":False,"reason":"poi_not_external"}
    if touch_bar["t"]!=shift["touch_at"] or not (touch_bar["l"]<=poi["high"] and touch_bar["h"]>=poi["low"]):
        return {"eligible":False,"reason":"external_poi_not_tested"}
    if not (entry>phase["extreme"] if long else entry<phase["extreme"]):
        return {"eligible":False,"reason":"entry_beyond_deviation_stop"}
    return dict(eligible=True,reason="experimental_geometry_only",structural_stop_anchor=phase["extreme"],
                target_boundary=bounds["high"] if long else bounds["low"],poi=poi)

class TDA:
    def __init__(self, history):
        self.bars={**history,"1d":aggregate(history["4h"],DAY),
                   "1w":aggregate(history["4h"],7*DAY,4*DAY)}
        self.opens={tf:[b["t"] for b in rows] for tf,rows in self.bars.items()}
        self.cache={}
    def snapshot(self,tf,at,limit=299):
        n=bisect_right(self.opens[tf],at-STEPS[tf])
        return self.bars[tf][max(0,n-limit):n]
    def phase(self,tf,at):
        seq=self.snapshot(tf,at)
        if not seq:
            return dict(phase="unknown",range=None,inside_bar=None)
        key=(tf,seq[-1]["t"])
        if key not in self.cache:
            p=structure(seq,STEPS[tf],at)
            r=fib_range(seq,STEPS[tf],at) if tf in ("1w","1d","4h","1h") else None
            ib=patterns(seq,STEPS[tf]) if tf in ("1w","1d","4h") else []
            self.cache[key]=(p,r,ib[-1] if ib else None)
        p,r,m=self.cache[key]
        return dict(**p,range=r,inside_bar=dict(low=m.low,high=m.high,confirmed_at=m.formed,
                    mother_open=m.mother_open) if m else None)
    def lifecycle(self,bounds,at):
        if not bounds:return None
        lo=bisect_right(self.opens["15m"],bounds["confirmed_at"]-1)
        hi=bisect_right(self.opens["15m"],at-900)
        return range_state(bounds,self.bars["15m"][lo:hi],900,at)
    def evaluate(self,row,at):
        direction=row["direction"];sc=row["shift_close_utc"];entry=row["entry"]
        head=row.get("correction_head_open",row.get("shift_evidence",{}).get("touch_at"))
        q=current_shift(self.snapshot("15m",sc),sc,direction,head)
        frames={}
        decisions=[]
        for group,tfs in GROUPS.items():
            frames[group]={}
            for tf in tfs:
                p=self.phase(tf,at)
                for kind in ("range","inside_bar"):
                    bounds=p[kind]
                    state=self.lifecycle(bounds,at)
                    if state is None:continue
                    p[kind+"_state"]=state
                    p[kind+"_entry_position"]=(entry-bounds["low"])/(bounds["high"]-bounds["low"]) if bounds["high"]>bounds["low"] else None
                    if not q or bounds["confirmed_at"]>q["touch_at"]:continue
                    conservative=deviation_evidence(bounds,state,q,entry,at)
                    # Verify actual origin state independently at the decision.
                    origin=row.get("origin_poi")
                    if origin is None:
                        origins=row.get("origin_pois",[])
                    else:
                        origins=[origin]
                    outside_results=[]
                    touch=next((b for b in self.snapshot("15m",sc) if b["t"]==q["touch_at"]),None)
                    for z in origins:
                        z={**z,"tf":z.get("tf",z.get("htf"))}
                        ztf=z["tf"]
                        if ztf not in ("1h","4h"):continue
                        step=STEPS[ztf];bars=self.snapshot(ztf,at)
                        if not bars or bars[0]["t"]>z["available_at"]:continue
                        active=not any((b["c"]<z["low"] if direction=="long" else b["c"]>z["high"])
                                       for b in bars if b["t"]>=z["available_at"])
                        if z["kind"]=="FVG":
                            # Full wick fill from M15, not merely the own-TF body.
                            left=bisect_right(self.opens["15m"],z["available_at"]-1)
                            right=bisect_right(self.opens["15m"],at-900)
                            seq=self.bars["15m"][left:right]
                            if [b["t"] for b in seq]!=list(range(z["available_at"],at//900*900,900)):active=False
                            if any((b["l"]<=z["low"] if direction=="long" else b["h"]>=z["high"]) for b in seq):active=False
                            # Existing depth gate also requires actual test evidence.
                            if active:
                                sub={t:{"bars":self.snapshot(t,at)} for t in ("5m","15m","1h","4h")}
                                active=fvg_test_depth(sub,ztf,z,q["touch_at"]+900,q["touch_at"],at)["valid"]
                        elif z["kind"]=="OB":
                            active=active and bool(qualified_ob(z,bars,step))
                        else:
                            active=False # IFVG/RB origin policy still unvalidated for this route
                        z["state"]="active" if active else "unverified"
                        outside_results.append(aggressive(bounds,state,q,entry,z,touch,at))
                    decisions.append(dict(tf=tf,kind=kind,conservative=conservative,aggressive=outside_results))
                frames[group][tf]=p
        # Monthly data is not sufficient for reliable confirmed structure from this archive.
        frames["HTF"]["1mo"]={"phase":"unverified_not_enough_warmup"}
        # Assess actual entry barriers, not just the Shift-close price.
        fr={t:{"bars":self.snapshot(t,at)} for t in ("5m","15m","1h","4h","1d")}
        barriers=nearest_barriers(fr,{"direction":direction,"shift_price":entry},at)
        return dict(timeframes=frames,shift=q,shift_source="frozen_qm" if q else "not_matched",
                    deviation_models=decisions,entry_barriers=barriers,existing_fta=row.get("fta"),
                    scope="historical_evidence_only")
