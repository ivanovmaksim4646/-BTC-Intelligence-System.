"""Historical research using frozen production M15 gate, admission and lifecycle.
No live file writes, synthetic market flow, or exchange order requests.
"""
import argparse
import bisect
from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.okx_m15_structural_gate import evaluate as structural_gate
from src.okx_paper_signal_v1 import evaluate as signal_gate
from src.forward_paper_journal_v1 import admit, advance, stats
from src.okx_outcome_tracker_v1 import check_bar

VENUE="OKX BTC-USDT-SWAP"
BASE_SHA="d64369521894ebbfb2f898a6b2124e9ab71c4e1f"
FRAMES={"5m":("5m",300),"15m":("15m",900),"1h":("1H",3600),"4h":("4H",14400)}
WINDOW=299
LATENCY=120
START="2025-12-10"
HALF_START="2026-06-10"
END="2026-12-10"
ROOT=Path("research/live-parity-results")
CACHE=Path(".live-parity-cache")

def utc_date(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def now_at(close):
    return dt.datetime.fromtimestamp(close+LATENCY,dt.timezone.utc)

def first_required(start,step):
    return start//step*step-WINDOW*step

def validate_history(bars,start,end,step):
    expected=list(range(start,end//step*step,step))
    if [b["t"] for b in bars]!=expected:
        raise ValueError(f"gap/duplicate/coverage error: {step=} expected {len(expected)} got {len(bars)}")
    if any(not check_bar(b) or min(b["o"],b["h"],b["l"],b["c"])<=0 for b in bars):
        raise ValueError("invalid historical OHLC")
    return bars

def fetch_page(bar,cursor):
    query=urlencode({"instId":"BTC-USDT-SWAP","bar":bar,"limit":300,"after":cursor*1000})
    url="https://www.okx.com/api/v5/market/history-candles?"+query
    for attempt in range(5):
        try:
            with urlopen(Request(url,headers={"User-Agent":"BTC-Intelligence-research/1.0","Accept":"application/json"}),timeout=30) as resp:
                d=json.load(resp)
            if str(d.get("code"))!="0" or not isinstance(d.get("data"),list) or not d["data"]:
                raise ValueError("empty/error historical candle page")
            time.sleep(.25)
            return d["data"]
        except (OSError,ValueError) as exc:
            if attempt==4:raise
            time.sleep(2**attempt)

def download(tf,start,end):
    bar,step=FRAMES[tf]; lower=first_required(start,step)
    CACHE.mkdir(exist_ok=True)
    file=CACHE/f"{tf}-{lower}-{end}.json"
    if file.exists():
        return validate_history(json.loads(file.read_text()),lower,end,step)
    cursor=end//step*step
    result=[]
    pages=0
    while cursor>lower:
        raw=fetch_page(bar,cursor)
        last=cursor
        for row in raw:
            if len(row)<9 or str(row[8])!="1":raise ValueError("unclosed/invalid row")
            ms=int(row[0]); t=ms//1000
            if ms%1000 or t%step or t>=last or t+step>end:raise ValueError("invalid history cursor/order")
            last=t
            if t>=lower:
                o,h,l,c=map(float,row[1:5])
                result.append(dict(t=t,o=o,h=h,l=l,c=c))
        if last>=cursor:raise ValueError("cursor stalled")
        cursor=last;pages+=1
        if pages%50==0:print(tf,"pages",pages,"oldest",dt.datetime.fromtimestamp(cursor,dt.timezone.utc),flush=True)
    bars=validate_history(result[::-1],lower,end,step)
    file.write_text(json.dumps(bars,separators=(",",":")))
    print(tf,len(bars),"bars verified",flush=True)
    return bars

def indexes(history):
    return {tf:[b["t"] for b in bars] for tf,bars in history.items()}

def snapshot_at(history,idx,close):
    now=now_at(close)
    frames={}
    for tf,(_,step) in FRAMES.items():
        right=bisect.bisect_right(idx[tf],close-step)
        bars=history[tf][max(0,right-WINDOW):right]
        if len(bars)!=WINDOW or bars[-1]["t"]+step!=close//step*step:
            raise ValueError("incomplete closed-bar snapshot")
        frames[tf]={"status":"ok","bars":bars}
    return {"source":VENUE,"status":"verified","collected_at_utc":now.isoformat(),"timeframes":frames}

def structural_preview(snapshot,close):
    now=now_at(close)
    observed=structural_gate(snapshot,now)
    if observed["status"]!="observed":raise ValueError("structural gate unavailable: "+str(observed["reasons"]))
    # The current M15 structural admission explicitly allows missing context.
    # This is simulated historical clock metadata, NOT a historical OF observation.
    missing=["macro","breadth","liquidation_heatmap","reconciled_flow_4h","historical_spot_futures_flow","historical_oi","historical_funding","historical_tradingview"]
    confluence={"source":VENUE,"classification":"okx_confluence_research_only","generated_at_utc":now.isoformat(),"m5_close_s":close,"missing":missing,"conflicts":[],"watch_direction":None}
    gate={"source":VENUE,"classification":"independently_reconstructed_okx_paper_hypotheses","generated_at_utc":now.isoformat(),
          "diagnostics":{"latest_m5_close_s":close},"m15_structural_gate":{k:v for k,v in observed.items() if k!="structural_research"},"structural_research":observed["structural_research"],"reasons":observed["reasons"]}
    return signal_gate(confluence,gate,now),observed

def run(history,start,end,label):
    idx=indexes(history)
    rows=[]; rejections=Counter(); evaluated=0; skipped_active=0
    unique_shifts=set(); proposals=set()
    bars=history["5m"]
    lo=bisect.bisect_left(idx["5m"],start);hi=bisect.bisect_left(idx["5m"],end)
    if hi-lo!=(end-start)//300:raise ValueError("test coverage mismatch")
    for i in range(lo,hi):
        b=bars[i];close=b["t"]+300;now=now_at(close)
        if rows and rows[-1]["status"] in ("pending","open"):
            rows[-1]=advance(rows[-1],bars[max(0,i-359):i+1],now)
        if rows and rows[-1]["status"] in ("pending","open"):
            skipped_active+=1
            continue
        snapshot=snapshot_at(history,idx,close)
        preview,observed=structural_preview(snapshot,close)
        evaluated+=1
        for q in observed["shifts"]:
            unique_shifts.add((q["direction"],q["shift_close"]))
        for p in observed["structural_research"]:
            key=(p.get("episode_id"),p.get("htf"),p.get("poi_kind"),p.get("poi_formed"))
            if key not in proposals:
                proposals.add(key)
                if p.get("status")!="paper_candidate":rejections[p.get("reason","unknown")]+=1
        candidate=admit(preview,rows,now,enabled=True)
        if candidate:
            rows.append(candidate)
        if (i-lo)%2880==0:
            print(label,"progress",i-lo,"/",hi-lo,"orders",len(rows),flush=True)
    return report(rows,start,end,label,evaluated,skipped_active,len(unique_shifts),rejections)

def report(rows,start,end,label,evaluated,skipped_active,shifts,rejections):
    s=stats(rows)
    closed=sorted([x for x in rows if x["status"] in ("win","loss","be")],key=lambda x:x["closed_at"])
    gain=sum(max(0,x["pnl_usd"]) for x in closed)
    loss=-sum(min(0,x["pnl_usd"]) for x in closed)
    equity=peak=1000.;dd=0.;curve=[{"t":start,"equity":equity}]
    streak=max_streak=0
    for x in closed:
        equity+=x["pnl_usd"];peak=max(peak,equity)
        dd=max(dd,100*(peak-equity)/peak)
        streak=streak+1 if x["status"]=="loss" else 0
        max_streak=max(max_streak,streak)
        curve.append({"t":x["closed_at"],"equity":equity})
    def breakdown(key):
        groups=defaultdict(list)
        for x in rows:groups[str(x.get(key,"unknown"))].append(x)
        return {k:stats(v) for k,v in sorted(groups.items())}
    return {"label":label,"start_utc":dt.datetime.fromtimestamp(start,dt.timezone.utc).isoformat(),
      "end_exclusive_utc":dt.datetime.fromtimestamp(end,dt.timezone.utc).isoformat(),
      "production_base_sha":BASE_SHA,"scope":"production_M15_structural_routes_only_not_full_OF",
      "assumed_decision_latency_seconds":LATENCY,"snapshot_closed_bars_per_tf":WINDOW,
      "funding_included":False,"cost_policy":"unchanged production fixed round-trip cost model",
      "intrabar_ambiguity":"production censoring; excluded from win/loss, not assumed profitable",
      "closed_equity_drawdown_pct":dd,"profit_factor_usd":gain/loss if loss else None,
      "expectancy_r":s["total_r"]/len(closed) if closed else None,"max_loss_streak":max_streak,
      "evaluated_m5":evaluated,"skipped_active_m5":skipped_active,"unique_qm_shifts":shifts,
      "rejections_unique_proposals_first_observed":dict(rejections),
      "orders":len(rows),"filled_count_including_censored":sum("fill_bar" in x for x in rows),
      "by_direction":breakdown("direction"),"by_model":breakdown("model"),"by_entry_poi":breakdown("poi_kind"),
      "cancellation_reasons":dict(Counter(x.get("cancel_reason") for x in rows if x["status"]=="cancelled")),
      "stats":s,"equity_curve":curve,"journal":rows}

def write_result(result,history):
    ROOT.mkdir(parents=True,exist_ok=True)
    result["history"]={tf:{"count":len(bars),"first_open":bars[0]["t"],"last_open":bars[-1]["t"],
        "sha256":hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()} for tf,bars in history.items()}
    path=ROOT/(result["label"]+".json")
    path.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("journal","equity_curve")},allow_nan=False),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    end=utc_date(END)
    start=utc_date(START if args.mode=="full" else "2026-12-07")
    history={tf:download(tf,start,end) for tf in FRAMES}
    if args.mode=="smoke":
        write_result(run(history,start,end,"smoke-3d"),history)
    else:
        write_result(run(history,utc_date(HALF_START),end,"six-month"),history)
        write_result(run(history,start,end,"365-day"),history)

if __name__=="__main__":
    main()
