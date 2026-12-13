"""Audit actual admitted #21A and #13 trades; no trading changes or PnL optimization."""
import bisect, datetime as dt, html, json
from collections import defaultdict
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_tda20_recognition as rec
from src.okx_structural_trailing_comparison_research_v1 import digest

ROOT=Path("research/tda21-entry-audit")
SOURCE=Path("research/tda21-results")
CLOSED={"win","loss","be"}
STEP={"5m":300,"15m":900,"1h":3600,"4h":14400,"1d":86400}

def utc(t):
    return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()

def read(name):
    return json.loads((SOURCE/name).read_text())

def closed_window(history,idx,tf,t,n):
    right=bisect.bisect_right(idx[tf],t-STEP[tf])
    return history[tf][max(0,right-n):right]

def touch_audit(bars,zone,t,d):
    if not zone or zone.get("tf") not in ("1h","4h") or t is None:
        return {"status":"not_applicable"}
    i=next((i for i,b in enumerate(bars) if b["t"]==t),None)
    if i is None:return {"status":"missing"}
    z=zone;overlap=lambda b: b["l"]<=z["high"] and b["h"]>=z["low"]
    if not overlap(bars[i]):return {"status":"no_overlap"}
    first=i
    while first>0 and bars[first-1]["t"]>=z["available_at"] and overlap(bars[first-1]):
        first-=1
    # A continuous visit is not automatically wrong: a fresh reaction can occur
    # within it. These flags describe evidence, not course-validity verdicts.
    before=bars[first-1] if first>0 else None
    approach="unknown" if before is None else (
        "expected_side" if (before["l"]>z["high"] if d=="long" else before["h"]<z["low"]) else "other_side")
    return {"status":"observed","prior_overlap":first<i,
            "visit_first_open":bars[first]["t"],"minutes_since_visit_start":(t-bars[first]["t"])//60,
            "approach":approach,"touch_inside_close":z["low"]<=bars[i]["c"]<=z["high"],
            "coverage_reaches_availability":bars[0]["t"]<=z["available_at"]}

def fta_candidates(frames,d,e,t):
    opp="short" if d=="long" else "long"
    out=[]
    for z in rec.zones(frames["15m"]["bars"],"15m",t,opp):
        if rec.zone_state(z,frames,t)!="active":continue
        inside=z["low"]<=e<=z["high"]
        dist=0 if inside else z["low"]-e if d=="long" else e-z["high"]
        if dist<0:continue
        # IFVG repeat policy and OB validity not adjudicated here.
        out.append({**z,"distance":dist,"inside":inside,
                    "quality":"freshness_checked" if z["kind"]=="FVG" else "provisional"})
    return sorted(out,key=lambda z:(z["distance"],z["available_at"]))

def analyze(row,history,idx):
    t=int(dt.datetime.fromisoformat(row["issued_at_utc"]).timestamp())-base.LATENCY
    shift=row["shift_close_utc"];d=row["direction"]
    assert t>=shift and t%300==0
    frames=base.snapshot_at(history,idx,t)["timeframes"]
    q=row.get("shift_evidence") or {}
    z=row.get("origin_poi")
    risk=abs(row["entry"]-row["stop_loss"])
    assert risk>0
    nearest=fta_candidates(frames,d,row["entry"],t)
    fta=nearest[0] if nearest else None
    planned=row.get("m15_fta_at_entry_plan")
    # No retrospective FTA data; evaluate only closed candles at issue time.
    omitted_ifvg=bool(fta and fta["kind"]=="IFVG" and
                      (not planned or fta["distance"]<planned["distance"]))
    touches=touch_audit(frames["15m"]["bars"],z,q.get("touch_at"),d)
    return {"id":row["id"],"source":row.get("admission_source","control13"),
            "direction":d,"status":row["status"],"r":row["r_multiple"],"issue_close":t,
            "shift_close":shift,"entry":row["entry"],"sl":row["stop_loss"],"tp":row["take_profit"],
            "entry_kind":row["poi_kind"],"origin":z,"origin_candidates":row.get("origin_pois",[]),
            "touch":touches,"shift_evidence":{k:q.get(k) for k in ("touch_at","swing_at","swing_level","extreme","shift_price","pivot_proxy","pivot_1_2_agree","daily_context_status")},
            "planned_m15_fta":planned,"nearest_m15_candidate":fta,
            "nearest_candidate_distance_gross_r":fta["distance"]/risk if fta else None,
            "closer_provisional_ifvg_not_in_plan":omitted_ifvg if q else None,
            "legacy_fta":row.get("fta"),"legacy_fta_kind":row.get("fta_kind"),
            "exit_reason":row.get("exit_reason"),"fill_bar":row.get("fill_bar"),"closed_at":row.get("closed_at")}

def panel(bars,tf,zones,levels,events):
    if not bars:return "<p>No covered candles</p>"
    w,h,left,right=1040,270,14,840
    vals=[p for b in bars for p in (b["l"],b["h"])]
    # Keep out-of-range levels in textual journal rather than distorting chart.
    lo,hi=min(vals),max(vals);pad=max(1,(hi-lo)*.08);lo-=pad;hi+=pad
    y=lambda p:10+(hi-p)/(hi-lo)*(h-38)
    x=lambda i:left+(i+.5)*(right-left)/len(bars)
    s=[f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg"><rect width="{w}" height="{h}" fill="#101820"/>']
    for z,label,color in zones:
        if not z or z["high"]<lo or z["low"]>hi:continue
        a,b=max(lo,z["low"]),min(hi,z["high"])
        # Show zone only after its documented availability.
        j=next((i for i,b in enumerate(bars) if b["t"]>=z.get("available_at",bars[0]["t"])),None)
        if j is None:continue
        xx=x(j);yy=y(b);hh=max(1,y(a)-yy)
        s.append(f'<rect x="{xx:.1f}" y="{yy:.1f}" width="{right-xx:.1f}" height="{hh:.1f}" fill="{color}" opacity=".21"/><text x="{right+4}" y="{yy+10:.1f}" fill="{color}" font-size="11">{html.escape(label)} {z["high"]:.1f}</text>')
    for i,b in enumerate(bars):
        xx=x(i);color="#24c6a2" if b["c"]>=b["o"] else "#f27777";bw=max(1,(right-left)/len(bars)*.62)
        s.append(f'<line x1="{xx:.2f}" x2="{xx:.2f}" y1="{y(b["h"]):.2f}" y2="{y(b["l"]):.2f}" stroke="{color}"/><rect x="{xx-bw/2:.2f}" y="{min(y(b["o"]),y(b["c"])):.2f}" width="{bw:.2f}" height="{max(1,abs(y(b["o"])-y(b["c"]))):.2f}" fill="{color}"/>')
    for p,label,color in levels:
        if p is not None and lo<=p<=hi:
            s.append(f'<line x1="{left}" x2="{right}" y1="{y(p):.1f}" y2="{y(p):.1f}" stroke="{color}" stroke-dasharray="4 3"/><text x="{right+4}" y="{y(p):.1f}" fill="{color}" font-size="11">{html.escape(label)} {p:.1f}</text>')
    for t,label,color in events:
        if t is None:continue
        i=next((i for i,b in enumerate(bars) if b["t"]<=t<b["t"]+STEP[tf]),None)
        if i is not None:
            xx=x(i);s.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="8" y2="{h-27}" stroke="{color}" stroke-dasharray="3 3"/><text x="{xx:.1f}" y="14" fill="{color}" font-size="10">{html.escape(label)}</text>')
    for i in sorted({0,len(bars)//2,len(bars)-1}):
        s.append(f'<text x="{x(i):.1f}" y="{h-5}" fill="#c6d1de" font-size="11" text-anchor="{"start" if i==0 else "end" if i==len(bars)-1 else "middle"}">{utc(bars[i]["t"])[5:16]}</text>')
    return "".join(s)+"</svg>"

def render(row,a,history,idx):
    t=a["issue_close"];q=a["shift_evidence"];z=a["origin"]
    e=[(q["touch_at"],"touch","#f5b84a"),(q["swing_at"],"swing","#cad7e5"),
       (a["shift_close"]-900,"shift","#ffffff")]
    levels=[(row["entry"],"Entry","#a8d7ff"),(row["stop_loss"],"SL","#ff8888"),(row["take_profit"],"TP","#45dfa7")]
    ret={"low":row["poi_low"],"high":row["poi_high"],"available_at":row["poi_available_at"]}
    out=[f'<section id="{row["id"]}"><h2>{a["source"]} | {utc(t)} | {row["direction"].upper()} | {row["status"]} {row["r_multiple"]:+.2f}R</h2>']
    out.append("<p>Decision panels: closed candles only, no subsequent bars. Blue = origin; purple = entry POI; amber = opposing candidate (provisional where marked). Levels are recorded plans, not proof of validity.</p>")
    for tf,n in (("1d",45),("4h",100),("1h",100),("15m",100)):
        zz=[]
        if z and z.get("tf")==tf:zz.append((z,"Origin "+z["kind"],"#498de0"))
        for origin in a["origin_candidates"]:
            if origin.get("timeframe")==tf:zz.append((origin,"Origin "+origin["kind"],"#498de0"))
        if row.get("htf")==tf:zz.append((ret,"Entry "+row["poi_kind"],"#b68ce8"))
        if tf=="15m" and a["nearest_m15_candidate"]:
            f=a["nearest_m15_candidate"];zz.append((f,"FTA candidate "+f["kind"],"#f5b84a"))
        lv=levels+([(q["swing_level"],"Broken swing","#ffffff"),(q["extreme"],"Extreme","#f5b84a")] if tf=="15m" else [])
        out.append(f"<h3>{tf.upper()} — at decision</h3>"+panel(closed_window(history,idx,tf,t,n),tf,zz,lv,e))
    # Separate actual post-decision outcome from information available to the bot.
    lo=bisect.bisect_left(idx["5m"],t-12*300)
    hi=bisect.bisect_left(idx["5m"],row["closed_at"])
    span=history["5m"][lo:hi]
    if len(span)>240:
        out.append("<h3>M5 outcome — first 120 / final 120 bars, middle omitted</h3>")
        chunks=[span[:120],span[-120:]]
    else:
        out.append("<h3>M5 outcome — after decision</h3>");chunks=[span]
    for b in chunks:
        out.append(panel(b,"5m",[],levels,[(row.get("fill_bar"),"fill","#a8d7ff"),(row.get("closed_at",0)-300,"exit bar","#f5b84a")]))
    out.append("<details><summary>Recorded evidence</summary><pre>"+html.escape(json.dumps(a,indent=2))+"</pre></details></section>")
    return "".join(out)

def groups(rows,fn):
    d=defaultdict(list)
    for r in rows:d[str(fn(r))].append(r)
    return {k:{"closed":len(v),"win":sum(x["status"]=="win" for x in v),"loss":sum(x["status"]=="loss" for x in v),"R":sum(x["r"] for x in v)} for k,v in sorted(d.items())}

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    control=read("365-day-tda21-control.json");all_=read("365-day-tda21-all.json")
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,b in history.items():
        assert digest(b)==control["history"][tf]["sha256"]==all_["history"][tf]["sha256"],tf
    history["1d"]=rec.daily_bars(history["4h"]);idx=base.indexes(history)
    sets=[r for r in all_["journal"] if r["admission_source"]=="supplemental20" and r["status"] in CLOSED]
    baseline=[r for r in control["journal"] if r["status"] in CLOSED]
    assert len(sets)==44 and len(baseline)==60
    ROOT.mkdir(parents=True,exist_ok=True)
    records=[];page=["<!doctype html><meta charset='utf-8'><title>TDA21 trade evidence</title><style>body{background:#101820;color:#e3edf3;font:15px system-ui;max-width:1100px;margin:20px auto;padding:10px}svg{width:100%;height:auto}section{border-top:1px solid #576879;margin:30px 0}pre{white-space:pre-wrap;font-size:12px}</style><h1>TDA21 entry evidence audit — actual OKX OHLC</h1><p>All 44 closed supplemental orders and all 60 closed control orders. No cherry-picked examples. UTC. Decision and outcome separated. Flags are diagnostic, not new filters.</p>"]
    for row in sets+baseline:
        a=analyze(row,history,idx);records.append(a);page.append(render(row,a,history,idx))
    (ROOT/"charts.html").write_text("".join(page))
    (ROOT/"evidence.json").write_text(json.dumps(records,indent=2,allow_nan=False)+"\n")
    ex=records[:len(sets)]
    summary={"history_hash_parity":True,"supplemental_closed":len(ex),"control_closed":len(baseline),
        "by_touch_prior_overlap":groups(ex,lambda r:r["touch"].get("prior_overlap","n/a")),
        "by_touch_approach":groups(ex,lambda r:r["touch"].get("approach","n/a")),
        "by_closer_provisional_ifvg":groups(ex,lambda r:r["closer_provisional_ifvg_not_in_plan"]),
        "by_origin":groups(ex,lambda r:r["origin"]["tf"]+"/"+r["origin"]["kind"]),
        "limitations":["Audit only; no new backtest or production changes.",
        "Continuous overlap is diagnostic, not invalidation. An IFVG/OB candidate is provisional, not verified FTA.",
        "Controls lack new touch/shift evidence fields; do not reconstruct them as if they were logged.",
        "Historical candles only, no OF/funding/heatmap. D1 aggregated from H4.",
        "Original course screenshots not recovered; stored course specification used."]}
    (ROOT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print("TDA21_ENTRY_AUDIT",json.dumps(summary,allow_nan=False),flush=True)

if __name__=="__main__":main()
