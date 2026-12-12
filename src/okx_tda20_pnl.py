"""TDA20 recognition -> annual PnL, offline only; unchanged #13 lifecycle."""
import json
import datetime as dt
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo
from src import okx_tda20_recognition as rec
from src import okx_tda_v18_pnl as replay
from src import okx_live_parity_replay_v1 as base

ROOT=Path("research/tda20-pnl-results")
WARSAW=ZoneInfo("Europe/Warsaw")
ORIGINAL_PLANS=replay.plans

def convert(row):
    if row["status"]!="recognized":
        return []
    origins=[z for z in row["origins"] if z["state"]=="active"]
    for k in row["key_levels"]:
        if k["state"]=="unswept_in_available_history":
            origins.append(dict(tf="KEY",kind=k["kind"],low=k["level"],high=k["level"],
                formed=k["available_at"],available_at=k["available_at"],direction=row["direction"]))
    if row["session"]:
        v=row["session"]["asia_level"]
        t=row["touch_at"]
        origins.append(dict(tf="SESSION",kind="Asia_London_Sweep",low=v,high=v,
            formed=t,available_at=t+900,direction=row["direction"]))
    return [{**row,"working_poi":z} for z in origins]

def fta_at(frames,d,e,close):
    # Active verified FVG and qualified OB. Unverified IFVG/OB remain annotations.
    opp="short" if d=="long" else "long"
    options=[]
    for z in rec.zones(frames["15m"]["bars"],"15m",close,opp):
        if rec.zone_state(z,frames,close)!="active":continue
        if z["kind"]=="IFVG":continue
        if z["kind"]=="OB" and not rec.qualified_ob(z,frames["15m"]["bars"],900):continue
        inside=z["low"]<=e<=z["high"]
        dist=0 if inside else z["low"]-e if d=="long" else e-z["high"]
        if dist<0:continue
        options.append({**z,"distance":dist,"entry_inside":inside,"active":True})
    return min(options,key=lambda z:z["distance"]) if options else None

def plans(frames,qs,close,mode,reject):
    with patch.object(replay,"fta_at",fta_at):
        rows=ORIGINAL_PLANS(frames,qs,close,mode,reject)
    # Recognition may report multiple contexts for one reaction. Replay already
    # admits at most one order per direction + M15 close and one active position.
    out=[]
    for p in rows:
        q=p["shift_evidence"]
        p["model"]="TDA20_"+mode.upper()
        out.append(p)
    return out

def time_group(t):
    x=dt.datetime.fromtimestamp(t,dt.timezone.utc).astimezone(WARSAW)
    if x.weekday()>=5:return "weekend"
    h=x.hour
    return "Asia_02_08" if 2<=h<8 else "London_08_11" if 8<=h<11 else "NY_research_13_22" if 13<=h<22 else "other"

def groups(rows,key):
    g=defaultdict(list)
    for r in rows:g[key(r)].append(r)
    return {k:base.stats(v) for k,v in sorted(g.items())}

def compact(r):
    return {k:r[k] for k in ("stats","orders","filled_count_including_censored",
        "closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak",
        "by_entry_poi","by_direction","by_origin_tf","by_origin_kind","by_session_time",
        "exit_reasons","stop_moves","cancellation_reasons","rejections_unique_proposals_first_observed") if k in r}

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    assert end-start==365*86400
    # Reproduce audit on identical historical candles. Local downloader caches
    # within this job; audit independently asserts #13 history hash parity.
    rec.main()
    audit=json.loads((rec.ROOT/"summary.json").read_text())
    control=json.loads(replay.CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,b in history.items():assert replay.digest(b)==control["history"][tf]["sha256"],tf
    idx=base.indexes(history);ev=defaultdict(list);seen=set()
    for line in (rec.ROOT/"events.jsonl").open():
        row=json.loads(line)
        for q in convert(row):
            z=q["working_poi"];k=(q["direction"],q["shift_close"],q["touch_at"],z["tf"],z["kind"],z["low"],z["high"],z["available_at"])
            if k in seen:continue
            seen.add(k);ev[q["shift_close"]].append(q)
    assert ev and all(q["shift_close"]==t for t,qs in ev.items() for q in qs)
    print("TDA20_PNL_INPUT",len(ev),"unique shift closes",len(seen),"context candidates",flush=True)
    ROOT.mkdir(parents=True,exist_ok=True);base.ROOT=ROOT
    results={}
    with patch.object(replay,"plans",plans):
        for mode in ("direct","retest"):
            r=replay.run(history,idx,ev,start,end,mode)
            r["label"]="365-day-tda20-"+mode
            r["scope"]="TDA20 recognized contexts only; fixed TP and M15 structural trailing #13; no 1R FTA veto"
            rows=r["journal"]
            r["by_origin_tf"]=groups(rows,lambda x:x["origin_poi"]["tf"])
            r["by_origin_kind"]=groups(rows,lambda x:x["origin_poi"]["kind"])
            r["by_session_time"]=groups(rows,lambda x:time_group(x["shift_evidence"]["shift_close"]))
            base.write_result(r,history)
            results[mode]=compact(r)
    summary={"history_hash_parity":True,"audit":audit["counts"],"unique_candidate_closes":len(ev),
        "context_candidates_deduplicated":len(seen),"control_13":compact(control),"variants":results,
        "limitations":["Only recognized audit rows; uncertain IFVG and OB origins excluded unless another verified origin or key/session exists",
        "Retest retains legacy entry planner including existing width and shift/FTA containment checks; no new 1R proximity veto",
        "Direct uses actual next eligible M5 open and verified target; key/session levels are zero-width structural anchors, not fabricated POIs",
        "NY 13-22 Warsaw is reporting bucket only, not an implemented NY setup; Asia 02-08 and London 08-11 follow existing session module",
        "Independent portfolios, one pending/open order at a time per portfolio; no forced trade count",
        "No historical funding/order flow/liquidation maps; original screenshots not independently rechecked; pivot and touch-window proxies inherited",
        "No production changes"]}
    (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TDA20_PNL_COMPARISON",json.dumps(summary,allow_nan=False),flush=True)

if __name__=="__main__":main()
