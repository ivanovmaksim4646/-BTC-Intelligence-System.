"""Research-only independent higher liquidity and key level contexts.
A price level is not a POI zone; neither path requires an MTF POI.
"""
from src.okx_entry_evidence_gate_v1 import confirmed_pivots
from src.okx_poi_context_research_v1 import FormationPolicy, TF

MAJOR_MODEL="MAJOR_LIQUIDITY_SWEEP_M15"
KEY_MODEL="KEY_LEVEL_REACTION_M15"

class IndependentContextPolicy(FormationPolicy):
    def __init__(self,history):
        super().__init__(history)
        self.context_cache={}
    def untapped(self,start,end,side,level):
        """Check exact prior touches with the finest aligned history.
        Never inspect the sweep candle or an incomplete higher candle.
        None indicates incomplete coverage, not an unswept level.
        """
        if start>end:return None
        sources=[]
        for step in (900,3600,14400,86400):
            seq=self.interval(step,start,end)
            sources.append((step,{b["t"]:b for b in seq}))
        t=start
        while t<end:
            match=next(((s,idx[t]) for s,idx in sources if t in idx and t+s<=end),None)
            if match is None:return None
            step,b=match
            if (b[side]>=level if side=="h" else b[side]<=level):return False
            t+=step
        return True
    def context(self,q):
        direction=q["direction"];head=q["head_open"]
        key=(direction,head)
        if key in self.context_cache:return self.context_cache[key]
        evidence=self._context(q)
        self.context_cache[key]=evidence
        return evidence
    def _context(self,q):
        direction=q["direction"];head=q["head_open"];short=direction=="short"
        if direction not in ("long","short") or head+900>q["shift_close"]:return None
        seq=self.interval(900,head,head+900)
        if len(seq)!=1:return None
        b=seq[0];side="h" if short else "l"
        def sweep(level):
            return b["h"]>level>b["c"] if short else b["l"]<level<b["c"]
        def reaction(level):
            return b["h"]>=level>b["c"] if short else b["l"]<=level<b["c"]
        major=[];levels=[]
        # Confirmed H1/H4 swings are a research proxy for substantial liquidity
        # relative to M15. No M15-only micro pivots qualify independently.
        for step in (14400,3600):
            bars=self.prefix(step,head)
            for p in reversed(confirmed_pivots(bars,step,"long" if short else "short",head)):
                level=p["level"]
                if sweep(level) and self.untapped(p["pivot_at"]+step,head,side,level) is True:
                    major.append({"type":"higher_swing_liquidity_sweep","tf":TF[step],"level":level,
                         "pivot_open":p["pivot_at"],"confirmed_at":p["confirmed_at"],"sweep_open":head})
        # Distinguish named historical levels from POI. A fresh wick-through
        # and reclaim is a liquidity sweep; an exact touch/rejection or a
        # later rejection of a previously tested key level is a level reaction.
        for name,level,available,key_side in self.key_levels(head):
            if key_side!=side or not reaction(level):continue
            fresh=self.untapped(available,head,side,level)
            if fresh is None:continue
            e={"type":"key_level_reaction","name":name,"level":level,"available_at":available,
                "reaction_open":head,"previously_untouched":fresh}
            if sweep(level) and fresh:
                major.append({**e,"type":"key_level_liquidity_sweep","sweep_open":head})
            else:
                levels.append(e)
        if major:return {"model":MAJOR_MODEL,"context_type":"major_liquidity_sweep","evidence":major,"key_level_reactions":levels}
        if levels:return {"model":KEY_MODEL,"context_type":"key_level_reaction","evidence":levels}
        return None
