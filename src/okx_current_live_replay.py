"""Historical structural route only; reuse live admission and journal, never write live files."""
import argparse, datetime as dt, json
from bisect import bisect_right
from collections import Counter
from pathlib import Path
from src.okx_history_365 import download, STEPS
from src.okx_m15_structural_gate import evaluate as structural
from src.okx_paper_signal_v1 import evaluate as preview
from src.forward_paper_journal_v1 import admit, advance, stats
from src.okx_market_context_v1 import valid_bar

VENUE="OKX BTC-USDT-SWAP"
UTC=dt.timezone.utc
END=int(dt.datetime(2026,12,10,tzinfo=UTC).timestamp())
YEAR=END-365*86400
HALF=int(dt.datetime(2026,6,10,tzinfo=UTC).timestamp())
# A fixed latency is a research assumption, not historical receipt evidence.
LATENCY=90
LOOKBACK=300

def stamp(t):
    return dt.datetime.fromtimestamp(t,UTC)

def load_history(start,end):
    frames={}
    for tf,step in STEPS.items():
        frames[tf]=download(tf,start-LOOKBACK*step,end)
        print(tf,len(frames[tf]),flush=True)
    return frames

def replay(frames,start,end):
    if start%14400 or end%14400 or start>=end:raise ValueError("period")
    closes={}
    for tf,step in STEPS.items():
        bars=frames[tf]
        if not bars or not all(valid_bar(b) for b in bars):raise ValueError("invalid bars "+tf)
        if any(b["t"]%step for b in bars) or any(b["t"]-a["t"]!=step for a,b in zip(bars,bars[1:])):
            raise ValueError("gapped history "+tf)
        if bars[0]["t"]>start-LOOKBACK*step or bars[-1]["t"]+step<end:raise ValueError("coverage "+tf)
        closes[tf]=[b["t"]+step for b in bars]
    rows=[]; funnel=Counter(); rejections=Counter(); peak=1000.; dd=0.; m5=frames["5m"]
    for close in range(start,end+1,300):
        i=bisect_right(closes["5m"],close)
        now=stamp(close+LATENCY)
        # Match the live journal's maximum 360-bar shift context, and never pass future bars.
        if rows and rows[-1]["status"] in ("pending","open"):
            rows[-1]=advance(rows[-1],m5[max(0,i-360):i],now)
            if rows[-1]["status"] in ("win","loss","be"):
                equity=stats(rows)["equity_usd"];peak=max(peak,equity)
                dd=max(dd,(peak-equity)/peak)
        if close==end:break
        funnel["decision_slots"]+=1
        if rows and rows[-1]["status"] in ("pending","open"):
            funnel["active_order_slots"]+=1
            continue
        prefix={}
        for tf in STEPS:
            j=bisect_right(closes[tf],close)
            prefix[tf]={"status":"ok","bars":frames[tf][max(0,j-LOOKBACK):j]}
        snapshot={"source":VENUE,"status":"verified","collected_at_utc":now.isoformat(),"timeframes":prefix}
        gate=structural(snapshot,now)
        if gate["status"]!="observed":raise ValueError("invalid causal gate "+str(gate["reasons"]))
        funnel["evaluated_slots"]+=1
        plans=gate["structural_research"]
        funnel["candidate_observations"]+=len(plans)
        rejections.update(p.get("reason","unknown") for p in plans if p["status"]!="paper_candidate")
        # No synthetic TradingView, CVD, OI or order book. Structural route explicitly
        # permits missing advisory context. Legacy order-flow route is not evaluated.
        meta={"source":VENUE,"classification":"okx_confluence_research_only","generated_at_utc":now.isoformat(),
              "m5_close_s":close,"missing":["macro","breadth","liquidation_heatmap","historical_order_flow","historical_oi","historical_order_book"],"conflicts":[]}
        evidence={"source":VENUE,"classification":"independently_reconstructed_okx_paper_hypotheses",
                  "generated_at_utc":now.isoformat(),"diagnostics":{"latest_m5_close_s":close},
                  "structural_research":plans,"m15_structural_gate":gate}
        signal=preview(meta,evidence,now)
        row=admit(signal,rows,now,enabled=True)
        if row:rows.append(row);funnel["admitted"]+=1
    result=stats(rows)
    closed=[r for r in rows if r["status"] in ("win","loss","be")]
    gains=sum(max(0,r["pnl_usd"]) for r in closed);loss=sum(max(0,-r["pnl_usd"]) for r in closed)
    return {"classification":"historical_structural_route_research_only","source":VENUE,"start":stamp(start).isoformat(),"end_exclusive":stamp(end).isoformat(),
            "lookback_closed_bars":LOOKBACK,"simulated_latency_seconds":LATENCY,"funding_included":False,
            "historical_flow_included":False,"max_realized_drawdown_pct":dd*100,
            "profit_factor":gains/loss if loss else None,"expectancy_r":result["total_r"]/len(closed) if closed else None,
            "statistics":result,"funnel":dict(funnel),"candidate_rejection_observations":dict(rejections),
            "by_direction":{d:stats([r for r in rows if r["direction"]==d]) for d in ("long","short")},
            "orders":rows}

def main():
    p=argparse.ArgumentParser();p.add_argument("--smoke",action="store_true");a=p.parse_args()
    start=END-2*86400 if a.smoke else YEAR
    frames=load_history(start,END)
    out=Path("research/current-live-replay-results");out.mkdir(parents=True,exist_ok=True)
    for label,lo in ([("smoke",start)] if a.smoke else [("365d",YEAR),("6m",HALF)]):
        r=replay(frames,lo,END)
        (out/(label+".json")).write_text(json.dumps(r,indent=2)+"\n")
        print(label,json.dumps({k:v for k,v in r.items() if k!="orders"}),flush=True)

if __name__=="__main__":main()
