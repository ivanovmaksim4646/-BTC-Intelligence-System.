"""Immutable paper-trade evidence charts from the verified OKX M5 archive."""
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from src.okx_outcome_tracker_v1 import check_bar, read_jsonl, VENUE

DATA = Path("data")
OUT = DATA / "paper-trade-charts-v1"
MANIFEST = DATA / "BTC-paper-trade-charts-v1.json"
TERMINAL = {"win", "loss", "be", "cancelled", "expired"}

def epoch(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str):
        try:
            parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return int(parsed.timestamp())
        except ValueError:
            pass
    return None

def select_bars(archive, cutoff, seconds, count=80):
    if seconds not in (300, 900) or type(cutoff) is not int:
        raise ValueError("invalid timeframe or cutoff")
    end = cutoff // seconds * seconds
    index = {}
    for b in archive:
        if not check_bar(b):
            raise ValueError("invalid archive bar")
        if b["t"] in index and index[b["t"]] != b:
            raise ValueError("conflicting archive bar")
        index[b["t"]] = b
    result = []
    # Work backward from the last fully closed bar. Never bridge a gap.
    for t in range(end-seconds, end-(count+1)*seconds, -seconds):
        group = [index.get(s) for s in range(t, t+seconds, 300)]
        if any(x is None for x in group):
            break
        result.append({"t":t, "o":group[0]["o"], "h":max(x["h"] for x in group),
                       "l":min(x["l"] for x in group), "c":group[-1]["c"]})
    if len(result) < 12:
        raise ValueError("insufficient contiguous closed candles at cutoff")
    return result[::-1]

def levels(row, phase):
    result = []
    for key, label, color in (("entry","Entry","#2463a6"),("stop_loss","SL","#b42318"),
                              ("take_profit","TP","#087443"),("fta","FTA","#a15c00"),
                              ("active_stop_loss","Active SL","#9a3412"),
                              ("exit_price","Exit","#6941c6")):
        if phase == "signal" and key in ("active_stop_loss","exit_price"):
            continue
        v = row.get(key)
        if type(v) in (int,float) and math.isfinite(v) and v>0:
            if key == "active_stop_loss" and v == row.get("stop_loss"):
                continue
            result.append((label, v, color))
    return result

def outcome_cutoff(row):
    for key in ("closed_at","cancelled_at"):
        v=epoch(row.get(key))
        if v:
            return v,key
    if row.get("status") == "expired":
        v=epoch(row.get("expires_at"))
        if v:
            return v,"expires_at"
    v=epoch(row.get("last_processed"))
    return (v+300,"last_processed_closed_bar") if v else (None,None)

def render(row, archive, cutoff, phase, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from matplotlib.ticker import StrMethodFormatter
    frames = [(900, "M15"), (300,"M5")]
    series = [(sec,label,select_bars(archive,cutoff,sec)) for sec,label in frames]
    fig, axes = plt.subplots(2, 1, figsize=(13, 9), constrained_layout=True)
    zone = ZoneInfo("Europe/Warsaw")
    stamp = lambda t: dt.datetime.fromtimestamp(t,dt.timezone.utc).astimezone(zone).strftime("%d.%m %H:%M")
    status = row.get("status","") if phase == "outcome" else "signal issued"
    fig.suptitle(f"{VENUE} | {row['direction'].upper()} | PAPER | {phase.upper()} | {status}\n"
                 f"{row.get('model','model not recorded')} | {row['id']} | cutoff {stamp(cutoff)} Warsaw",
                 fontsize=13, fontweight="bold")
    for ax,(sec,label,bars) in zip(axes,series):
        first=bars[0]["t"]; last=bars[-1]["t"]+sec
        ax.set_title(f"{label} | closed OHLC | {stamp(first)} – {stamp(last)}",loc="left")
        for i,b in enumerate(bars):
            color="#087443" if b["c"]>=b["o"] else "#b42318"
            ax.vlines(i,b["l"],b["h"],color=color,linewidth=0.9)
            height=abs(b["c"]-b["o"])
            if height:
                ax.add_patch(Rectangle((i-.32,min(b["o"],b["c"])),.64,height,
                                       facecolor=color,edgecolor=color))
            else:
                ax.hlines(b["o"],i-.32,i+.32,color=color)
        low,high=row.get("poi_low"),row.get("poi_high")
        if (type(low) in (int,float) and type(high) in (int,float)
                and math.isfinite(low) and math.isfinite(high) and 0<low<high):
            ax.axhspan(low,high,color="#64748b",alpha=.14,label=f"Recorded {row.get('poi_kind','POI')} zone")
        for name,value,color in levels(row,phase):
            ax.axhline(value,color=color,linestyle="--",linewidth=.9,label=f"{name} {value:,.2f}")
        events=[("M15 Shift (bot)",epoch(row.get("shift_close_utc")))]
        if phase=="outcome":
            fill=epoch(row.get("fill_bar"))
            events += [("Fill interval",fill),("BE effective",epoch(row.get("be_effective_from")))]
        for name,t in events:
            if t is not None and first<=t<=last:
                x=(t-first)/sec-.5
                ax.axvline(x,color="#475569",linestyle=":",linewidth=1,label=f"{name} {stamp(t)}")
        ticks=list(range(0,len(bars),max(1,len(bars)//7)))
        ax.set_xticks(ticks,[stamp(bars[i]["t"]) for i in ticks],fontsize=8)
        ax.set_xlim(-.8,len(bars)-.2)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.set_ylabel("USDT")
        ax.grid(alpha=.15)
        ax.legend(loc="upper left",fontsize=7,ncol=3)
    fig.text(.01,.002,"Exchange OHLC reconstruction, not exchange UI screenshot. Markers are journal evidence; absent factors are not inferred.",fontsize=8)
    tmp=path.with_suffix(".tmp")
    try:
        fig.savefig(tmp,format="png",dpi=130,facecolor="white")
        tmp.replace(path)
    finally:
        plt.close(fig)
        if tmp.exists(): tmp.unlink()

def main():
    archive,bad=read_jsonl(DATA/"BTC-okx-m5-closed-history-v1.jsonl")
    if bad: raise ValueError("corrupt closed OHLC archive")
    rows=json.loads((DATA/"BTC-forward-paper-journal-v1.json").read_text())
    previous=json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    old=previous.get("records",{})
    OUT.mkdir(parents=True,exist_ok=True)
    records={}
    for row in rows:
        ident=row.get("id")
        if (row.get("paper_only") is not True or row.get("source")!=VENUE
                or not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{24}",ident)):
            continue
        phases=[("signal",epoch(row.get("issued_at_utc")),"issued_at_utc")]
        status=row.get("status","")
        if status in TERMINAL or status.startswith("censored"):
            cutoff,basis=outcome_cutoff(row)
            phases.append(("outcome",cutoff,basis))
        record={}
        for phase,cutoff,basis in phases:
            path=OUT/f"{ident}-{phase}.png"
            prior=old.get(ident,{}).get(phase,{})
            item={"source":VENUE,"cutoff_utc_epoch":cutoff,"cutoff_basis":basis,
                  "timeframes":["15m","5m"],"status":"unavailable"}
            if (prior.get("status")=="ready" and prior.get("cutoff_utc_epoch")==cutoff
                    and path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==prior.get("sha256")):
                record[phase]=prior
                continue
            try:
                if cutoff is None: raise ValueError("missing event timestamp")
                render(row,archive,cutoff,phase,path)
                item.update(status="ready",path=path.as_posix(),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            except (ValueError,OSError) as exc:
                item["reason"]=str(exc)
            record[phase]=item
        records[ident]=record
    tmp=MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema_version":"1.0","source":VENUE,"paper_only":True,
                               "records":records},indent=2)+"\n")
    tmp.replace(MANIFEST)
    print("Paper chart evidence:",sum(p["status"]=="ready" for r in records.values() for p in r.values()),"ready")

if __name__=="__main__":
    main()
