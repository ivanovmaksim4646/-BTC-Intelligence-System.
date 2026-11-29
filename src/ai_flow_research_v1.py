"""Independent experimental AI flow models. No live execution, no user journal."""
import math,json,datetime as dt
from pathlib import Path
from statistics import median
from src.okx_outcome_tracker_v1 import read_jsonl,check_bar
from src.forward_paper_journal_v1 import advance,stats
D=Path("data")
MODELS=("AI_MOMENTUM","AI_REVERSAL")
def features(index,bars,end):
    times=list(range(end-15*300,end,300))
    if any(t not in bars or not check_bar(bars[t]) for t in times):return None
    if any((i,t+300) not in index for i in ("BTC-USDT","BTC-USDT-SWAP") for t in times):return None
    data={}
    for i in ("BTC-USDT","BTC-USDT-SWAP"):
        vals=[index[i,t+300] for t in times]
        try:
            v=[float(x["volume_btc_reconciled"]) for x in vals];d=[float(x["delta_btc_reconciled"]) for x in vals]
        except (ValueError,TypeError,KeyError):return None
        if any(not math.isfinite(a) or not math.isfinite(z) or a<=0 or abs(z)>a for a,z in zip(v,d)):return None
        data[i]=[sum(d[-3:])/sum(v[-3:]),sum(d[-6:-3])/sum(v[-6:-3]),sum(v[-3:])/(3*median(v[:12]))]
    candles=[bars[t] for t in times]
    return data,candles
def ideas(index,bars,end):
    f=features(index,bars,end)
    if f is None:return []
    data,c=f
    spot,swap=(data[i] for i in ("BTC-USDT","BTC-USDT-SWAP"))
    e=c[-1]["c"];prev=c[-4]["c"];out=[]
    for sign in (1,-1):
        momentum=sign*spot[0]>=.15 and sign*swap[0]>=.10 and min(spot[2],swap[2])>=1.5 and sign*(e-prev)>0 and sign*(e-(max(x["h"] for x in c[-4:-1]) if sign==1 else min(x["l"] for x in c[-4:-1])))>0
        reversal=sign*spot[1]>=.15 and sign*swap[1]>=.10 and sign*(c[-4]["c"]-c[-7]["c"])<0 and sign*spot[0]>.05 and sign*swap[0]>.05 and sign*(e-prev)>0 and sign*(e-(max(x["h"] for x in c[-4:-1]) if sign==1 else min(x["l"] for x in c[-4:-1])))>0
        for model,ok in zip(MODELS,(momentum,reversal)):
            if not ok:continue
            recent=c[-6:] if model=="AI_REVERSAL" else c[-3:]
            stop=(min(x["l"] for x in recent)*.9997 if sign==1 else max(x["h"] for x in recent)*1.0003)
            # Fixed net 2R experimental target, not claimed liquidity target.
            cost=e*.0014;risk=abs(e-stop)+cost;tp=e+sign*(2*risk+cost)
            if min(e,stop,tp)>0:out.append(dict(model=model,direction="long" if sign==1 else "short",entry=e,stop_loss=stop,take_profit=tp,cost_bps=14,entry_close_utc=end))
    return out
def replay(index,bars):
    journals={m:[] for m in MODELS}
    for t in sorted(bars):
        end=t+300;now=dt.datetime.fromtimestamp(end,dt.timezone.utc)
        for rows in journals.values():
            if rows and rows[-1]["status"] in ("pending","open"):rows[-1]=advance(rows[-1],[bars[t]],now)
        # All observations through the closed bar only. Next M5 can fill.
        for p in ideas(index,bars,end):
            rows=journals[p["model"]]
            if rows and rows[-1]["status"] in ("pending","open"):continue
            equity=stats(rows)["equity_usd"]
            if equity<=0:continue
            e=p["entry"];risk=abs(e-p["stop_loss"])+e*.0014;q=min(equity*.01/risk,equity*5/e)
            rows.append(dict(p,id=f"{p['model']}:{end}",status="pending",paper_only=True,eligible_from=end,expires_at=end+900,last_processed=t,quantity_btc=q,risk_usd=q*risk))
    return journals
def main():
    bars,bad=read_jsonl(D/"BTC-okx-m5-closed-history-v1.jsonl")
    if bad:raise ValueError("invalid candles")
    raw=json.loads((D/"BTC-okx-reconciled-m5-history.json").read_text())
    idx={}
    for x in raw:
        if x.get("volume_reconciled") is not True:continue
        if x["start_ms"]!=x["end_ms"]-300000 or x["end_ms"]%300000:raise ValueError("invalid flow interval")
        k=x["instrument"],x["end_ms"]//1000
        if k in idx:raise ValueError("duplicate")
        idx[k]=x
    bm={x["t"]:x for x in bars}
    rows=replay(idx,bm)
    out={"classification":"independent_ai_historical_research_only","rules_frozen":True,"funding_modeled":False,"flow_windows":len(idx),"candles":len(bm),"eligible_observation_count":sum(features(idx,bm,t+300) is not None for t in bm),"models":{m:stats(r) for m,r in rows.items()},"trades":rows,"production_enabled":False,"notion_written":False}
    D.mkdir(exist_ok=True)
    (D/"BTC-ai-research-v1.json").write_text(json.dumps(out,indent=2))
    print("AI_RESEARCH",json.dumps({k:v for k,v in out.items() if k!="trades"}))
if __name__=="__main__":main()
