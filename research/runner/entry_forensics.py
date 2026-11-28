"""Audit actual v6 executions, not a new strategy or parameter optimization."""
import json
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo
from html import escape
from research.baseline import replay as b
from research.baseline.dataset import START, END
from research.runner.inputs import verified_bars

SOURCE=Path("research/risk-results")
OUT=Path("research/entry-forensics")
def ts(s):return int(datetime.fromisoformat(s).timestamp())
def touch(x,e):return x.l<=e<=x.h
def reach(x,d,p):return x.h>=p if d==1 else x.l<=p
def session(t):
    x=datetime.fromtimestamp(t,ZoneInfo("Europe/Warsaw"))
    l=x.astimezone(ZoneInfo("Europe/London"));n=x.astimezone(ZoneInfo("America/New_York"))
    names=[]
    if 2<=x.hour<8:names.append("Asia")
    if 8<=l.hour<10:names.append("London")
    if 8<=n.hour<11:names.append("NY")
    return "+".join(names) or "outside_configured_windows"
def summarize(rows):
    c=Counter()
    for r in rows:
        c[r["outcome"]]+=1
        for k in ("earlier_entry_touch","prior_limit_level_crossed","stop_breached_after_shift_before_entry","fta_reached_before_order_after_formation","same_bar_touch_ambiguous","missing_shift_close","shift_body_beyond_pivot_unverified"):
            c[k]+=int(r[k])
    return dict(n=len(rows),outcomes={k:c[k] for k in ("TP","SL","gap_SL","BE","period_end")},net_R=sum(r["R"] for r in rows),
                median_delay_minutes=median(r["delay_min"] for r in rows) if rows else None,
                median_planned_RR=median(r["planned_rr"] for r in rows) if rows else None,
                earlier_entry_touch=c["earlier_entry_touch"],prior_limit_level_crossed=c["prior_limit_level_crossed"],
                stop_breached_after_shift_before_entry=c["stop_breached_after_shift_before_entry"],
                fta_reached_before_order_after_formation=c["fta_reached_before_order_after_formation"],
                same_bar_touch_ambiguous=c["same_bar_touch_ambiguous"],missing_shift_close=c["missing_shift_close"],
                shift_body_beyond_pivot_unverified=c["shift_body_beyond_pivot_unverified"])
def main():
    assert json.loads((SOURCE/"latest.json").read_text())["run_id"]=="46166233000"
    trades=json.loads((SOURCE/"trades.json").read_text())
    bars,pins=verified_bars(START,END,Path(".research-cache"))
    first=bars[0].t
    def period(lo,hi):
        return bars[max(0,(lo-first+299)//300):max(0,(hi-first+299)//300)]
    def at(t):
        a=period(t,t+300)
        return a[0] if a and a[0].t==t else None
    allrows=[];cases=[]
    for model,entries in trades.items():
        for p in entries:
            shift=p["shift_time"];fill=ts(p["entry_utc"]);end=ts(p["exit_utc"]);d=p["d"]
            e=p["entry_limit"];st=p["stop"];tp=p["target"];fta=p["fta"]
            placement=ts(p.get("retest_close_utc",p["setup_utc"]))
            before=period(shift,fill);preorder=period(shift,min(fill,placement))
            tests=[x for x in before if touch(x,e)]
            first_touch=tests[0].t if tests else None
            # A limit in a market-entry model is not a retest; report separately.
            limit=not p.get("market_next_open",False)
            zone=p.get("fta_zone")
            fta_start=max(shift,ts(zone["formed_utc"])) if zone else shift
            prior_fta=[x for x in period(fta_start,placement) if reach(x,d,fta)]
            exit_path=period(fill,end)
            interior=period(fill,max(fill,end-300))
            risk=abs(e-st)
            mfe=max([0]+[d*((x.h if d==1 else x.l)-e)/risk for x in interior])
            mae=max([0]+[-d*((x.l if d==1 else x.h)-e)/risk for x in interior])
            # BE counterfactual, strictly diagnostic; stop-first on ambiguity,
            # 24 hours after exit, no assumption about actual unobserved fill.
            cf=None
            if p["outcome"]=="BE":
                cf="unresolved_24h"
                for x in period(end,end+86400):
                    if reach(x,-d,st):cf="original_SL_first";break
                    if reach(x,d,tp):cf="original_TP_first";break
            shiftbar=at(shift-300)
            confirmed_price=shiftbar is not None and abs(shiftbar.c-p["shift_price"])<1e-6
            row=dict(model=model,entry_utc=p["entry_utc"],shift_utc=b.utc(shift),poi_tf=p["poi_tf"],poi=p["poi"],
                     direction=d,outcome=p["outcome"],R=p["R"],pnl=p["pnl"],planned_rr=p["planned_rr"],
                     session=session(fill),delay_min=(fill-shift)/60,setup_delay_min=(ts(p["setup_utc"])-shift)/60,
                     entry=e,stop=st,target=tp,fta=fta,anchor_kind=p["anchor_kind"],be_trigger=p.get("be_trigger"),
                     earlier_entry_touch=bool(limit and first_touch is not None and first_touch<fill),
                     prior_limit_level_crossed=bool(limit and any(touch(x,e) for x in preorder)),
                     first_touch_utc=b.utc(first_touch) if first_touch is not None else None,
                     stop_breached_after_shift_before_entry=any(reach(x,-d,st) for x in before),
                     fta_reached_before_order_after_formation=bool(limit and prior_fta),
                     same_bar_touch_ambiguous=bool(at(fill) and reach(at(fill),d,fta) and reach(at(fill),-d,st)),
                     missing_shift_close=not confirmed_price,shift_body_beyond_pivot_unverified=True,
                     mfe_before_exit_bar_R=mfe,mae_before_exit_bar_R=mae,be_counterfactual_24h=cf)
            allrows.append(row);cases.append((p,row))
    assert len(allrows)==297
    summary={"classification":"diagnostic_only","source_run":"46166233000","all":summarize(allrows),
             "by_model":{},"by_poi_tf":{},"by_poi":{},"by_session":{},"by_anchor":{},
             "BE_counterfactual_24h":dict(Counter(r["be_counterfactual_24h"] for r in allrows if r["be_counterfactual_24h"])),
             "limitations":["Model accounts overlap; not unique signals or a portfolio.",
                            "Earlier touches and pre-order FTA are observations, not proof of valid fills.",
                            "Shift close price verified from archive; broken pivot/displacement not persisted in v6 trade rows.",
                            "MFE/MAE exclude exit bar; BE alternative assumes original SL/TP held for at most 24h after exit; stop-first on ambiguous bar.",
                            "Sample charts show actual OHLC and stored levels, not discretionary validation."]}
    for outkey,key in (("by_model","model"),("by_poi_tf","poi_tf"),("by_poi","poi"),("by_session","session"),("by_anchor","anchor_kind")):
        groups=defaultdict(list)
        for r in allrows:groups[str(r[key])].append(r)
        summary[outkey]={k:summarize(v) for k,v in sorted(groups.items())}
    # Deterministic distributed sample: 30 losses, all represented model types
    # where possible, then evenly spaced extras in largest model.
    loss=[(p,r) for p,r in cases if r["outcome"] in ("SL","gap_SL")]
    groups=defaultdict(list)
    for p,r in loss:groups[r["model"]].append((p,r))
    chosen=[]
    for model,v in sorted(groups.items()):
        n=min(len(v),3)
        chosen.extend(v[round(i*(len(v)-1)/max(1,n-1))] for i in range(n))
    ids={(r["model"],r["entry_utc"]) for _,r in chosen}
    remain=[v for v in loss if (v[1]["model"],v[1]["entry_utc"]) not in ids]
    n=30-len(chosen)
    if n>0:chosen.extend(remain[round(i*(len(remain)-1)/max(1,n-1))] for i in range(n))
    assert len(chosen)==30
    summary["chart_sample_size"]=len(chosen)
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    (OUT/"cases.json").write_text(json.dumps(allrows,separators=(",",":"),allow_nan=False)+"\n")
    def draw(p,r,tf,lo_t,hi_t):
        xs=period(lo_t,hi_t)
        if tf>300:
            ag={}
            for x in xs:
                t=x.t//tf*tf
                old=ag.get(t)
                ag[t]=b.Bar(t,old.o if old else x.o,max(old.h,x.h) if old else x.h,min(old.l,x.l) if old else x.l,x.c,0,0)
            xs=list(ag.values())
        if not xs:return ""
        levels=[(r["entry"],"#245597","Entry"),(r["stop"],"#aa4444","SL"),(r["target"],"#28754c","TP"),(r["fta"],"#b27624","FTA")]
        z=p.get("zone")
        prices=[v.l for v in xs]+[v.h for v in xs]+[v[0] for v in levels]+([z[2],z[3]] if z else [])
        lo=min(prices);hi=max(prices)
        def yy(v):return 12+288*(hi-v)/max(hi-lo,1)
        w=900/len(xs);els=[]
        if z:
            els.append(f'<rect x="0" y="{yy(z[3]):.2f}" width="900" height="{max(1,yy(z[2])-yy(z[3])):.2f}" fill="#986fa5" opacity=".14"><title>Stored {r["poi"]} POI {z[2]} - {z[3]}</title></rect>')
        for i,x in enumerate(xs):
            cx=(i+.5)*w;color="#178061" if x.c>=x.o else "#be4242"
            els.append(f'<path d="M{cx:.2f},{yy(x.h):.2f} V{yy(x.l):.2f}" stroke="{color}"/><rect x="{cx-w*.32:.2f}" y="{min(yy(x.o),yy(x.c)):.2f}" width="{w*.64:.2f}" height="{max(1,abs(yy(x.c)-yy(x.o))):.2f}" fill="{color}"/>')
            for t,col in [(ts(r["shift_utc"]),"#663399"),(ts(r["entry_utc"]),"#245597")]:
                if x.t<=t<x.t+tf:els.append(f'<path d="M{cx:.2f},0 V320" stroke="{col}" stroke-dasharray="4 3"/>')
        for v,col,label in levels:
            y=yy(v);els.append(f'<path d="M0,{y:.2f} H900" stroke="{col}" stroke-dasharray="4 3"/><text x="905" y="{y+4:.2f}" font-size="12" fill="{col}">{label} {v:.1f}</text>')
        return f'<h3>{tf//60}m</h3><svg viewBox="0 0 1050 320">{"".join(els)}</svg>'
    html=["<!doctype html><meta charset=utf-8><title>Entry forensic sample</title><style>body{font:15px system-ui;max-width:1100px;margin:auto}section{border-bottom:1px solid #bbb;padding:20px 0}svg{width:100%;height:auto;background:#fafafa}pre{white-space:pre-wrap}</style><h1>30 actual losing trades — v6 audit</h1><p>Purple vertical = shift; blue vertical = entry. Shaded area = stored POI. Closed Binance archive candles, no discretionary labels invented.</p>"]
    for p,r in chosen:
        shift=ts(r["shift_utc"]);fill=ts(r["entry_utc"]);end=ts(p["exit_utc"])
        html.append(f'<section><h2>{escape(r["model"])} | {r["entry_utc"]} | {"LONG" if r["direction"]==1 else "SHORT"}</h2><p>{r["poi"]} {r["poi_tf"]//60}m; delay {r["delay_min"]:.0f} min; {r["outcome"]}</p>')
        html.append(draw(p,r,14400,shift-7*86400,shift+14400))
        html.append(draw(p,r,3600,shift-2*86400,fill+3600))
        html.append(draw(p,r,900,shift-6*3600,min(end+3600,fill+12*3600)))
        html.append(draw(p,r,300,shift-3600,min(end+1800,fill+4*3600)))
        html.append(f'<pre>{escape(json.dumps(r,indent=2))}</pre></section>')
    (OUT/"charts.html").write_text("".join(html))
    print("ENTRY_FORENSICS",json.dumps(summary["all"]))
if __name__=="__main__":main()
