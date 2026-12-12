"""TDA20 recognition audit only. No trade admission, fills, PnL or live writes."""
import bisect, json, html, datetime as dt
from collections import Counter, defaultdict
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src.okx_entry_evidence_gate_v1 import prior_poi_zones, fvg_test_depth, confirmed_pivots
from src.okx_m15_structural_gate import ob_zones, session_sweep_events
from src.okx_tda_v19 import qualified_ob, daily_bars, daily_context
from src.okx_structural_trailing_comparison_research_v1 import digest

ROOT=Path("research/tda20-recognition")
CONTROL=Path("research/structural-stop-trailing-results/365-day-trailing.json")
STEP={"15m":900,"1h":3600,"4h":14400,"1d":86400}
# Finite inspection horizon and pivot algorithms are explicit engineering proxies.
TOUCH_LOOKBACK=24

def shift_at(bars,i,direction,k=1):
    """First body close beyond nearest confirmed opposite pivot before touch.
    A newer extreme invalidates the old reaction, not the entire POI."""
    long=direction=="long";field="h" if long else "l"
    touch=bars[i];extreme=touch["l" if long else "h"]
    j=next((j for j in range(i-k-1,k-1,-1)
            if all((bars[j][field]>bars[n][field] if long else bars[j][field]<bars[n][field])
                   for n in range(j-k,j+k+1) if n!=j)),None)
    if j is None:return None
    level=bars[j][field]
    crosses=lambda b:b["c"]>level if long else b["c"]<level
    if any(crosses(b) for b in bars[j+1:i+1]):return None
    for b in bars[i+1:]:
        if (b["l"]<extreme if long else b["h"]>extreme):return None
        if crosses(b):
            if b is not bars[-1]:return None
            return dict(direction=direction,touch_at=touch["t"],extreme=extreme,
                        swing_at=bars[j]["t"],swing_level=level,shift_close=b["t"]+900,
                        shift_price=b["c"],pivot_proxy=k)
    return None

def overlap(b,z):return b["l"]<=z["high"] and b["h"]>=z["low"]
def beyond(b,z):return b["c"]<z["low"] if z["direction"]=="long" else b["c"]>z["high"]
def full(b,z):return b["l"]<=z["low"] if z["direction"]=="long" else b["h"]>=z["high"]

def zones(bars,tf,at,direction):
    step=STEP[tf]
    return [{**z,"tf":tf} for z in prior_poi_zones(bars,step,at,direction)+ob_zones(bars,step,at,direction)]

def zone_state(z,frames,at):
    # A POI is not invalidated by an arbitrary subordinate body close.
    # Ordinary FVG freshness uses wick fill; IFVG test depth is not assumed.
    tf=z["tf"];step=STEP[tf]
    own=[b for b in frames[tf]["bars"] if b["t"]>=z["available_at"] and b["t"]+step<=at]
    if any(beyond(b,z) for b in own):return "body_invalidated"
    if z["kind"]=="FVG":
        for low,size in STEP.items():
            if size>step:continue
            if any(full(b,z) for b in frames[low]["bars"] if b["t"]>=z["available_at"] and b["t"]+size<=at):
                return "full_fill"
    return "active"

def origins(frames,q,close):
    b=next(b for b in frames["15m"]["bars"] if b["t"]==q["touch_at"])
    out=[]
    for tf in ("1h","4h"):
        for z in zones(frames[tf]["bars"],tf,b["t"],q["direction"]):
            if not overlap(b,z):continue
            state=zone_state(z,frames,close)
            evidence=None
            if z["kind"]=="FVG" and state=="active":
                evidence=fvg_test_depth(frames,tf,z,b["t"]+900,b["t"],close)
                if not evidence["valid"]:state=evidence["reason"]
            elif z["kind"]=="OB" and state=="active":
                evidence=qualified_ob(z,frames[tf]["bars"],STEP[tf])
                if not evidence:state="OB_origin_factor_unverified"
            elif z["kind"]=="IFVG" and state=="active":
                state="IFVG_repeat_policy_unverified"
            out.append({**z,"state":state,"evidence":evidence,"role":"working_POI"})
    return out

def key_levels(frames,q):
    # Actual D1/W1 OHLC boundaries in UTC; session-specific Warsaw levels separate.
    at=q["touch_at"];long=q["direction"]=="long"
    b=next(b for b in frames["15m"]["bars"] if b["t"]==at)
    h4=frames["4h"]["bars"]; daily=frames["1d"]["bars"]
    prev=[x for x in daily if x["t"]+86400<=at]
    levels=[]
    if prev:levels.append(("PDL" if long else "PDH",prev[-1]["l" if long else "h"],prev[-1]["t"]+86400))
    day=dt.datetime.fromtimestamp(at,dt.timezone.utc)
    monday=int((day-dt.timedelta(days=day.weekday())).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    week=[x for x in prev if monday-604800<=x["t"]<monday]
    if len(week)==7:levels.append(("PWL" if long else "PWH",min(x["l"] for x in week) if long else max(x["h"] for x in week),monday))
    for tf in ("1h","4h"):
        for p in confirmed_pivots(frames[tf]["bars"],STEP[tf],"short" if long else "long",at):
            levels.append((tf+" swing SSL" if long else tf+" swing BSL",p["level"],p["confirmed_at"]))
    out=[]
    for name,v,since in levels:
        if not (b["l"]<v<b["c"] if long else b["h"]>v>b["c"]):continue
        # Never claim unswept if coverage doesn't reach the level's availability.
        seq=frames["15m"]["bars"]
        if since<seq[0]["t"]:
            fresh="unverified_history"
        else:
            fresh="previously_swept" if any((x["l"]<=v if long else x["h"]>=v) for x in seq if since<=x["t"]<at) else "unswept_in_available_history"
        out.append(dict(kind=name,level=v,available_at=since,state=fresh,role="key_level"))
    return out

def nearest_barriers(frames,q,close):
    opp="short" if q["direction"]=="long" else "long"
    entry=q["shift_price"];long=q["direction"]=="long";out={}
    for tf in STEP:
        found=[]
        for z in zones(frames[tf]["bars"],tf,close,opp):
            if zone_state(z,frames,close)!="active":continue
            inside=z["low"]<=entry<=z["high"]
            distance=0 if inside else z["low"]-entry if long else entry-z["high"]
            if distance<0:continue
            # OB/IFVG are annotated as provisional, not verified equivalently to FVG.
            found.append({**z,"distance_usd":distance,"inside":inside,
                          "role":"FTA" if tf=="15m" else "senior_obstacle",
                          "quality":"FVG_freshness_checked" if z["kind"]=="FVG" else "provisional_zone"})
        out[tf]=min(found,key=lambda z:z["distance_usd"]) if found else None
    return out

def annotate(frames,q,close,session=None):
    origin=origins(frames,q,close) if not session else []
    keys=key_levels(frames,q)
    if not origin and not keys and not session:return None
    good=[z for z in origin if z["state"]=="active"]
    pending=[z for z in origin if z["state"] in ("IFVG_repeat_policy_unverified","OB_origin_factor_unverified","fvg_depth_history_unavailable")]
    keygood=[z for z in keys if z["state"]=="unswept_in_available_history"]
    status="recognized" if good or keygood or session else "needs_review" if pending or keys else "origin_rejected"
    d1=[]
    for z in good:
        if z["tf"]=="4h":
            ctx=daily_context(frames,z,q["touch_at"],q["direction"])
            if ctx:d1.append(ctx)
    local=[]
    for z in zones(frames["15m"]["bars"],"15m",close,q["direction"]):
        if q["touch_at"]<=z["available_at"]<=close and zone_state(z,frames,close)=="active":
            local.append({**z,"role":"alternative_retest"})
    fta=nearest_barriers(frames,q,close)
    return {**q,"status":status,"origins":origin,"key_levels":keys,"session":session,
            "daily_context":d1,"daily_context_status":"strict_proxy_observed" if d1 else "not_established_not_a_veto",
            "entry_models":{"direct_shift_reference":q["shift_price"],"local_retest_alternatives":local},
            "barriers":fta,"fta_inside":bool(fta["15m"] and fta["15m"]["inside"]),
            "scope":"recognition_only_no_order_or_fill"}

def panel(bars,tf,row):
    if not bars:return ""
    n=len(bars);w=920;h=250;left=8;right=800
    lo=min(b["l"] for b in bars);hi=max(b["h"] for b in bars)
    # Include origin and FTA if relevant, not future bars.
    zs=[z for z in row["origins"] if z["tf"]==tf]
    f=row["barriers"].get(tf)
    if f:zs.append(f)
    for z in zs:lo=min(lo,z["low"]);hi=max(hi,z["high"])
    pad=max((hi-lo)*.05,1);lo-=pad;hi+=pad
    y=lambda p:10+(hi-p)/(hi-lo)*(h-35)
    x=lambda i:left+(i+.5)*(right-left)/n
    out=[f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg"><rect width="{w}" height="{h}" fill="#101820"/>']
    for z in zs:
        color="#e5aa42" if z.get("role") in ("FTA","senior_obstacle") else "#448fd3"
        yy=y(z["high"]);hh=max(1,y(z["low"])-yy)
        out.append(f'<rect x="{left}" y="{yy:.1f}" width="{right-left}" height="{hh:.1f}" fill="{color}" opacity=".18"/><text x="{right+3}" y="{yy+10:.1f}" fill="{color}" font-size="10">{html.escape(z["kind"])} {z["high"]:.1f}</text>')
    for i,b in enumerate(bars):
        xx=x(i);color="#22b99a" if b["c"]>=b["o"] else "#ef7474"
        bw=max(1,(right-left)/n*.62);yy=min(y(b["o"]),y(b["c"]));hh=max(1,abs(y(b["o"])-y(b["c"])))
        out.append(f'<line x1="{xx:.2f}" x2="{xx:.2f}" y1="{y(b["h"]):.2f}" y2="{y(b["l"]):.2f}" stroke="{color}"/><rect x="{xx-bw/2:.2f}" y="{yy:.2f}" width="{bw:.2f}" height="{hh:.2f}" fill="{color}"/>')
    if tf=="15m":
        for val,label,color in ((row["swing_level"],"Shift","#fafafa"),(row["extreme"],"Extreme","#f9c74f")):
            if val is not None and lo<=val<=hi:out.append(f'<line x1="{left}" x2="{right}" y1="{y(val):.1f}" y2="{y(val):.1f}" stroke="{color}" stroke-dasharray="4 3"/><text x="{right+3}" y="{y(val):.1f}" fill="{color}" font-size="10">{label} {val:.1f}</text>')
        for i,b in enumerate(bars):
            if b["t"]==row["touch_at"]:out.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="8" y2="{h-24}" stroke="#f9c74f" stroke-dasharray="3 3"/>')
    for i in (0,n-1):
        label=dt.datetime.fromtimestamp(bars[i]["t"],dt.timezone.utc).strftime("%m-%d %H:%M")
        out.append(f'<text x="{x(i):.1f}" y="{h-5}" fill="#b9c9d6" font-size="10" text-anchor="{"start" if i==0 else "end"}">{label}</text>')
    out.append("</svg>")
    return "".join(out)

def chart(history,idx,daily,row):
    close=row["shift_close"];parts=[]
    for tf in ("1d","4h","1h","15m"):
        if tf=="1d":bars=[b for b in daily if b["t"]+86400<=close][-45:]
        else:
            right=bisect.bisect_right(idx[tf],close-STEP[tf])
            bars=history[tf][max(0,right-85):right]
        parts.append(f"<h3>{tf.upper()} — closed OHLC through decision</h3>"+panel(bars,tf,row))
    return "".join(parts)

def main():
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    control=json.loads(CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    for tf,b in history.items():assert digest(b)==control["history"][tf]["sha256"],tf
    idx=base.indexes(history);daily=daily_bars(history["4h"]);di=[b["t"] for b in daily]
    ROOT.mkdir(parents=True,exist_ok=True)
    counts=Counter();groups=Counter();examples=defaultdict(list);episodes=set()
    with (ROOT/"events.jsonl").open("w") as f:
        for close in range(start+900,end+1,900):
            counts["m15_decisions"]+=1
            s=base.snapshot_at(history,idx,close);frames=s["timeframes"]
            endd=bisect.bisect_right(di,close-86400)
            frames["1d"]={"bars":daily[max(0,endd-60):endd]}
            bars=frames["15m"]["bars"];shifts={}
            for i in range(max(4,len(bars)-TOUCH_LOOKBACK-1),len(bars)-1):
                for d in ("long","short"):
                    a=shift_at(bars,i,d,1);b=shift_at(bars,i,d,2)
                    if a or b:
                        q=a or b
                        q["pivot_1_2_agree"]=bool(a and b and a["swing_at"]==b["swing_at"])
                        shifts[(d,q["touch_at"])]=q
            events=[]
            for q in shifts.values():
                counts["raw_shift_reactions"]+=1
                row=annotate(frames,q,close)
                if row:events.append(row)
                else:counts["no_context_detected"]+=1
            for e in session_sweep_events(bars,base.now_at(close)):
                if e["shift_close"]!=close or e["neckline"] is None:continue
                q={"direction":e["direction"],"touch_at":e["head_open"],"extreme":e["head"],"swing_at":None,
                   "swing_level":e["neckline"],"shift_close":close,"shift_price":bars[-1]["c"],"pivot_proxy":"legacy_session"}
                events.append(annotate(frames,q,close,e))
            for row in events:
                if not row:continue
                counts[row["status"]]+=1
                episodes.add((row["direction"],close))
                if row["session"]:groups["session"]+=1
                for z in row["origins"]:groups[z["tf"]+"/"+z["kind"]+"/"+z["state"]]+=1
                for z in row["key_levels"]:groups[z["kind"]+"/"+z["state"]]+=1
                f.write(json.dumps(row,allow_nan=False)+"\n")
                # Deterministic diverse examples, without using outcomes or PnL.
                kind="session" if row["session"] else row["status"]+("_inside_FTA" if row["fta_inside"] else "")
                tag=kind+"_"+row["direction"]
                if len(examples[tag])<3:examples[tag].append(row)
            if counts["m15_decisions"]%2880==0:print("AUDIT",dict(counts),flush=True)
    pages=["<!doctype html><meta charset='utf-8'><title>TDA20 recognition audit</title><style>body{background:#101820;color:#e3edf3;font:15px system-ui;max-width:980px;margin:20px auto;padding:10px}svg{width:100%;height:auto}section{border-top:1px solid #576879;margin:30px 0}pre{white-space:pre-wrap;font-size:12px}</style><h1>TDA20 — actual OKX closed candle audit</h1><p>No trades, returns, or invented fills. Blue: origin; amber: opposing zone. Examples selected before outcomes.</p>"]
    for tag,rows in sorted(examples.items()):
        for row in rows:
            pages.append("<section><h2>"+html.escape(tag+" "+dt.datetime.fromtimestamp(row["shift_close"],dt.timezone.utc).isoformat())+"</h2>"+chart(history,idx,daily,row)+"<pre>"+html.escape(json.dumps(row,indent=2))+"</pre></section>")
    (ROOT/"charts.html").write_text("".join(pages))
    summary={"counts":dict(counts),"unique_direction_shift_close":len(episodes),"origin_and_key_observations":dict(groups),"chart_examples":sum(map(len,examples.values())),"history_hash_parity":True,
             "limitations":["Recognition not financial backtest; multiple contexts may describe one episode","Course source is stored specification, original screenshots not re-opened","1/2 pivot and 24 M15 touch lookback are engineering proxies; no FTA distance veto","OB and IFVG uncertain cases explicitly marked; legacy session only Asia/London weekdays; NY, RB and range not implemented","D1 context uses existing strict proxy as annotation, not gate; weekly/daily levels UTC; only available-history unswept claims","No fills, SL/TP or PnL. No production changes."]}
    (ROOT/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print("TDA20",json.dumps(summary),flush=True)
if __name__=="__main__":main()
