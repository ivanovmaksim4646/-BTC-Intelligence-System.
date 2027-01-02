"""Replay TDA shadow evidence on closed historical candles, not a PnL backtest.

Input: JSON object mapping 5m,15m,1h,4h to chronological OHLC bar lists
with t=UTC open seconds, o/h/l/c (same schema as verified OKX snapshot).
Only supply genuine timestamped OKX data. Outputs all shadow candidates and
rejections with no synthetic fills, RR, equity or profitability.
"""
import argparse
import bisect
from collections import Counter
import datetime as dt
import json
from pathlib import Path
from src.okx_tda_v18 import evaluate
from src.okx_entry_evidence_gate_v1 import VENUE

STEPS={"5m":300,"15m":900,"1h":3600,"4h":14400}

def replay(history,start,end):
    indexes={}
    for tf,step in STEPS.items():
        bars=history[tf]
        ts=[b["t"] for b in bars]
        if not ts or any(b-a!=step for a,b in zip(ts,ts[1:])):
            raise ValueError("noncontiguous_"+tf)
        indexes[tf]=ts
    rows=[];rejections=Counter();count=0
    # One decision on each M15 close; no future candles in snapshots.
    for close in range(((start+899)//900)*900,end+1,900):
        now=dt.datetime.fromtimestamp(close,dt.timezone.utc)
        frames={}
        for tf,step in STEPS.items():
            k=bisect.bisect_right(indexes[tf],close-step)
            # Keep enough prior history to validate ordinary FVG test depth.
            frames[tf]={"status":"ok","bars":history[tf][max(0,k-600):k]}
        snapshot={"source":VENUE,"status":"verified","classification":"closed_futures_candles_research_only",
                  "collected_at_utc":now.isoformat(),"timeframes":frames}
        report=evaluate(snapshot,now)
        count+=1;rejections.update(report["rejections"]);rows.extend(report["candidates"])
    return {"classification":"historical_shadow_evidence_no_fills_no_pnl",
            "start":start,"end":end,"decisions":count,"candidates":rows,
            "rejection_counts":dict(rejections)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("history",type=Path);p.add_argument("--start",type=int,required=True)
    p.add_argument("--end",type=int,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.end<=a.start:raise ValueError("invalid_period")
    result=replay(json.loads(a.history.read_text()),a.start,a.end)
    a.out.write_text(json.dumps(result,indent=2))
    print("TDA shadow decisions",result["decisions"],"candidates",len(result["candidates"]))

if __name__=="__main__":main()
