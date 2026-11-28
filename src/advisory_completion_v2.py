"""Independent report-only enhancements. No execution, no provider raw feed republishing."""
import datetime as dt
import json, math, re, calendar, csv, io
from urllib.parse import urlencode
from pathlib import Path
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
from src.market_breadth_macro_v1 import fetch
from src.report_feed import timestamp
from src.advisory_events_v1 import btc_reaction
from src.advisory_context_v1 import Tables
from src.okx_rest_pagination_probe import request
DATA=Path("data")
OUTPUT=DATA/"BTC-advisory-completion-v2.json"
BLS={"CPI":"cpi","NFP_UNEMPLOYMENT":"empsit","PPI":"ppi"}
BOOTSTRAP=[("CPI","2026-11-10T13:30:00+00:00"),("NFP_UNEMPLOYMENT","2026-11-06T13:30:00+00:00"),("PPI","2026-11-13T13:30:00+00:00"),("GDP","2026-11-25T13:30:00+00:00"),("PERSONAL_INCOME_PCE","2026-11-25T13:30:00+00:00"),("FOMC","2026-10-28T18:00:00+00:00")]
SOURCES={k:"https://swolecharts.com/api/series/cvd?base=BTC&type="+k+"&range=6h&step=5m" for k in ("spot","perp")}
def read(name):
    try:return json.loads((DATA/name).read_text())
    except (OSError,ValueError):return {}
def num(x):return type(x) in (float,int) and math.isfinite(x)
def cvd(raw,kind,now):
    out={"status":"unavailable","source_url":SOURCES[kind],"classification":"provider_aggregate_cvd_not_sequence_certified"}
    if raw.get("db") is not True or raw.get("error") or raw.get("base")!="BTC" or raw.get("type")!=kind or raw.get("step")!=300000:return out
    ts,net,v=raw.get("t"),raw.get("net"),raw.get("v")
    if not isinstance(ts,list) or not isinstance(net,list) or not isinstance(v,list) or len(ts)!=len(net) or len(ts)!=len(v):return out
    # Provider t labels are bucket starts; only completed buckets, no interpolation.
    end=int(now.timestamp()*1000)//300000*300000
    rows={};conflicts=set()
    for t,n,x in zip(ts,net,v):
        if type(t) is not int or t%300000 or t+300000>end or not num(n) or not num(x):continue
        if t in rows and rows[t]!=(n,x):conflicts.add(t)
        rows[t]=(n,x)
    last=end-300000;points=[]
    for t in range(last,last-72*300000,-300000):
        if t not in rows or t in conflicts:break
        points.append((t,*rows[t]))
    if not points:return out
    points.reverse()
    # Do not silently interpret provider unknown units as BTC or USD.
    # Publish only direction, count and coverage, not raw aggregates.
    windows={}
    for n,label in ((1,"M5"),(3,"M15"),(12,"H1"),(48,"H4")):
        if len(points)<n:continue
        q=sum(x[1] for x in points[-n:])
        windows[label]={"net_direction":"LONG" if q>0 else "SHORT" if q<0 else "FLAT",
                        "bucket_count":n,"provider_unit":raw.get("unit")}
    return dict(out,status="provider_observed",last_closed_bucket_end_ms=end,
                contiguous_buckets=len(points),windows=windows,provider_gaps=bool(raw.get("gaps")),
                note="Recorded bucket labels checked; provider venue coverage and exchange trade sequence not certified.")
class Text(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[]
    def handle_data(self,d):self.parts.append(d)
def visible(html):
    p=Text();p.feed(html);return " ".join(" ".join(p.parts).split())
def number(s):
    try:
        x=float(s.replace(",","").replace("−","-"));return x if math.isfinite(x) else None
    except (ValueError,AttributeError):return None
def bls_actual(html,event,now):
    release=timestamp(event.get("release_at_utc"));category=event.get("category")
    if not release or release>now or category not in BLS:return {}
    local=release.astimezone(ZoneInfo("America/New_York"))
    s=visible(html)
    # Require the release date and period from the actual archived report.
    header=s[:16000]
    date=f"{local.strftime('%B')} {local.day}, {local.year}"
    if not re.search(r"\b"+re.escape(date)+r"\b",header):return {}
    headings={"CPI":"CONSUMER PRICE INDEX","NFP_UNEMPLOYMENT":"THE EMPLOYMENT SITUATION","PPI":"PRODUCER PRICE INDEXES"}
    m=re.search(headings[category]+r"\s*[-–—]\s*([A-Z]+)\s+(20\d\d)",s,re.I)
    if not m:return {}
    months={x.lower():i for i,x in enumerate(calendar.month_name) if x}
    month=months.get(m.group(1).lower())
    if not month:return {}
    period=f"{m.group(2)}-{month:02}"
    if dt.date(int(m.group(2)),month,1)>=local.date().replace(day=1):return {}
    body=s[m.end():m.end()+3500]
    out={}
    def add(title,value,unit,prev=None):
        if value is not None:out[title]={"series":title,"period":period,"unit":unit,"value":value,
          "previous_official":prev,"release_at_utc":release.isoformat(),"observed_at_utc":now.isoformat(),
          "source_url":archive_url(event),"first_release_verified":True}
    if category=="CPI":
        # Table A has seven monthly columns and a trailing unadjusted annual change.
        p=Tables();p.feed(html)
        for _,row in p.rows:
            if len(row)!=9:continue
            if row[0]=="All items":
                add("CPI m/m",number(row[-2]),"pct_mom",number(row[-3]))
                add("CPI y/y",number(row[-1]),"pct_yoy")
            elif row[0]=="All items less food and energy":
                add("Core CPI m/m",number(row[-2]),"pct_mom",number(row[-3]))
            if "CPI m/m" in out and "Core CPI m/m" in out:break
    if category=="NFP_UNEMPLOYMENT":
        q=re.search(r"(?:total )?nonfarm payroll employment (rose|increased|grew|fell|declined|decreased) by ([\d,]+)",body,re.I)
        if q:add("Non-Farm Employment Change",float(q[2].replace(",",""))/1000*(-1 if q[1].lower() in ("fell","declined","decreased") else 1),"thousand_jobs")
        else:
            q=re.search(r"nonfarm payroll employment\s*\(([+−-]?[\d,]+)\)",body,re.I)
            if q:add("Non-Farm Employment Change",number(q[1])/1000,"thousand_jobs")
        q=re.search(r"unemployment rate (?:was unchanged at|was|changed little at|held at|edged (?:up|down) to|rose to|fell to|increased to|decreased to) ([\d.]+) percent",body,re.I)
        if not q:q=re.search(r"unemployment rate\s*\(([\d.]+) percent\)",body,re.I)
        if q:add("Unemployment Rate",number(q[1]),"pct_rate")
    if category=="PPI":
        q=re.search(r"Producer Price Index for final demand (rose|increased|fell|decreased|declined) ([\d.]+) percent in ([A-Za-z]+), seasonally adjusted",body,re.I)
        if q and months.get(q[3].lower())==month:add("PPI m/m",number(q[2])*(-1 if q[1].lower() in ("fell","decreased","declined") else 1),"pct_mom")
    return out
def archive_url(event):
    t=timestamp(event["release_at_utc"]).astimezone(ZoneInfo("America/New_York"))
    return "https://www.bls.gov/news.release/archives/"+BLS[event["category"]]+"_"+t.strftime("%m%d%Y")+".htm"
def forecast_value(f,unit):
    if not isinstance(f,str):return None
    f=f.strip().replace(",","").replace("−","-")
    suffix="K" if unit=="thousand_jobs" else "%"
    if not f.upper().endswith(suffix):return None
    return number(f[:-1])
def ledger(prior,events,forecasts,now):
    start=now-dt.timedelta(days=90);index={}
    for row in prior:
        t=timestamp(row.get("release_at_utc"))
        if t and t>=start and isinstance(row.get("category"),str):index[(row["category"],t.isoformat())]=row
    for event in events:
        t=timestamp(event.get("release_at_utc"))
        if not t or t<start or event.get("classification")!="official_published_schedule_only":continue
        key=(event["category"],t.isoformat())
        index.setdefault(key,{"category":key[0],"release_at_utc":key[1],"event":event,"forecasts":{},"actuals":{},"reaction":None})
    for f in forecasts:
        t=timestamp(f.get("release_at_utc"));s=timestamp(f.get("forecast_observed_at_utc"))
        if not t or not s or not s<t or s>now:continue
        key=(f["category"],t.isoformat())
        row=index.get(key)
        if not row:continue
        old=row["forecasts"].get(f["title"],{})
        old_t=timestamp(old.get("forecast_observed_at_utc"))
        if old_t is None or s>old_t:row["forecasts"][f["title"]]=f
    return sorted(index.values(),key=lambda x:x["release_at_utc"])
VINTAGE_SPECS={
 "CPI":[("CPI m/m","CPIAUCSL","pct_mom",1),("Core CPI m/m","CPILFESL","pct_mom",1),("CPI y/y","CPIAUCNS","pct_yoy",12)],
 "NFP_UNEMPLOYMENT":[("Non-Farm Employment Change","PAYEMS","thousand_jobs",1),("Unemployment Rate","UNRATE","pct_rate",0)],
 "PPI":[("PPI m/m","PPIFIS","pct_mom",1)],
 "PERSONAL_INCOME_PCE":[("Core PCE Price Index m/m","PCEPILFE","pct_mom",1)],
 "GDP":[("Real GDP q/q annualized","A191RL1Q225SBEA","pct_saar",0)],
 "FOMC":[("Federal Funds target upper bound","DFEDTARU","pct_rate",0)]}
def vintage_url(series,day):
    return "https://alfred.stlouisfed.org/graph/alfredgraph.csv?"+urlencode({"id":series,"vintage_date":str(day),"cosd":str(day-dt.timedelta(days=460)),"coed":str(day)})
def vintage_csv(raw,series,day):
    reader=csv.DictReader(io.StringIO(raw));column=series+"_"+day.strftime("%Y%m%d")
    if not reader.fieldnames or column not in reader.fieldnames:raise ValueError("unverified_vintage_column")
    out={}
    for row in reader:
        try:d=dt.date.fromisoformat(row.get("observation_date",row.get("DATE","")));v=number(row[column])
        except (ValueError,TypeError,KeyError):continue
        if d<=day and v is not None:
            if d in out and out[d]!=v:raise ValueError("conflicting_vintage")
            out[d]=v
    return out
def shift_month(d,n):
    x=d.year*12+d.month-1-n
    return dt.date(x//12,x%12+1,1)
def vintage_metric(before,after,spec,day,category):
    title,series,unit,lag=spec
    if not before or not after:return None
    d=max(after)
    if category=="FOMC":
        # Daily target upper bound may be effective the following day; same-day only.
        if d!=day:return None
    elif category=="GDP":
        if d.day!=1 or d.month not in (1,4,7,10) or (day-d).days>190:return None
        if d in before and before[d]==after[d]:return None
    else:
        if d.day!=1 or d>=day.replace(day=1) or (day-d).days>75 or d in before:return None
    def value(data,period):
        if period not in data:return None
        a=data[period]
        if not lag:return a
        z=data.get(shift_month(period,lag))
        if z is None:return None
        if unit=="thousand_jobs":return a-z
        if z<=0:return None
        return round((a/z-1)*100,1)
    actual=value(after,d)
    if actual is None:return None
    prior=value(before,max(before))
    return {"series":title,"series_id":series,"period":d.isoformat(),"unit":unit,"value":actual,
      "previous_vintage_value":prior,"classification":"ALFRED_release_date_vintage_not_intraday_first_print",
      "vintage_date":str(day),"previous_vintage_date":str(day-dt.timedelta(days=1)),
      "source_url":vintage_url(series,day),"first_release_verified":False}
def vintage_actual(row,now):
    release=timestamp(row["release_at_utc"]);day=release.astimezone(ZoneInfo("America/New_York")).date()
    if release>now:return {}
    specs=VINTAGE_SPECS.get(row["category"],[])
    def load(spec):
        title,series,*_=spec
        try:
            prev=day-dt.timedelta(days=1)
            before=vintage_csv(fetch(vintage_url(series,prev)),series,prev)
            after=vintage_csv(fetch(vintage_url(series,day)),series,day)
            out=vintage_metric(before,after,spec,day,row["category"])
            if out:out.update(release_at_utc=release.isoformat(),observed_at_utc=now.isoformat())
            return title,out,None
        except Exception as e:return title,None,type(e).__name__
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(load,specs))
    row["vintage_errors"]={k:e for k,v,e in results if e}
    return {k:v for k,v,e in results if v}
HISTORICAL_RELEASES={
 ("GDP","2026-11-25T13:30:00+00:00"):"https://www.bea.gov/news/2026/gdp-second-estimate-and-corporate-profits-3rd-quarter-2026",
 ("PERSONAL_INCOME_PCE","2026-11-25T13:30:00+00:00"):"https://www.bea.gov/news/2026/personal-income-and-outlays-October-2026",
 ("FOMC","2026-10-28T18:00:00+00:00"):"https://www.federalreserve.gov/newsevents/pressreleases/monetary20261028a.htm"}
def fed_statement(html,row,now,url):
    release=timestamp(row["release_at_utc"]);local=release.astimezone(ZoneInfo("America/New_York"))
    s=visible(html)
    if f"{local.strftime('%B')} {local.day}, {local.year}" not in s or "Federal Reserve issues FOMC statement" not in s:return {}
    if not re.search(r"For release at 2:00 p\.m\.\s+E[DS]T",s,re.I):return {}
    m=re.search(r"target range for the federal funds rate (?:at|to|of)\s+(\d+(?:[.-]\d+)?(?:/\d+)?)\s+to\s+(\d+(?:[.-]\d+)?(?:/\d+)?)\s+percent",s,re.I)
    if not m:return {}
    def rate(x):
        if "/" in x:
            a,b=x.split("/")
            if "-" in a:
                whole,n=a.split("-");return float(whole)+float(n)/float(b)
            return float(a)/float(b)
        return float(x)
    low,high=rate(m[1]),rate(m[2])
    if not 0<=low<high<=25 or high-low>1:return {}
    return {"Federal Funds target upper bound":{"series":"Federal Funds target upper bound","period":local.date().isoformat(),
      "unit":"pct_rate","value":high,"target_lower_pct":low,"source_url":url,"release_at_utc":release.isoformat(),
      "observed_at_utc":now.isoformat(),"first_release_verified":True}}
def official_bea_actual(html,row,now,url):
    release=timestamp(row["release_at_utc"]);local=release.astimezone(ZoneInfo("America/New_York"))
    s=visible(html);date=f"{local.strftime('%B')} {local.day}, {local.year}"
    if date not in s or not re.search(r"RELEASE AT 8:30 a\.m\. E[DS]T",s,re.I):return {}
    def record(title,period,unit,val,prev=None,**extra):
        return {"series":title,"period":period,"unit":unit,"value":val,"previous_official":prev,
        "release_at_utc":release.isoformat(),"observed_at_utc":now.isoformat(),"source_url":url,"first_release_verified":True,**extra}
    if row["category"]=="GDP":
        head=re.search(r"GDP\s*\((Advance|Second|Third) Estimate\).*?([1-4])(?:st|nd|rd|th) Quarter (20\d\d)",s,re.I)
        m=re.search(r"Real gross domestic product\s*\(GDP\)\s*(increased|decreased) at an annual rate of ([\d.]+) percent",s,re.I)
        if not head or not m:return {}
        x=float(m[2])*(-1 if m[1].lower()=="decreased" else 1)
        previous=None
        if head[1].lower()!="advance":
            parser=Tables();parser.feed(html)
            for _,r in parser.rows:
                if len(r)==3 and r[0].strip().lower()=="real gdp" and number(r[-1])==x:
                    previous=number(r[-2]);break
        return {"Real GDP q/q annualized":record("Real GDP q/q annualized",f"{head[3]}-Q{head[2]}","pct_saar",x,previous,estimate_stage=head[1].lower())}
    head=re.search(r"Personal Income and Outlays,\s*([A-Za-z]+) (20\d\d)",s,re.I)
    if not head:return {}
    month=next((i for i,n in enumerate(calendar.month_name) if n.lower()==head[1].lower()),None)
    if not month:return {}
    period=f"{head[2]}-{month:02}"
    m=re.search(r"From the preceding month, the PCE price index.{0,220}?Excluding food and energy, the PCE price index (?:also )?(increased|decreased) ([\d.]+) percent",s,re.I)
    if m:return {"Core PCE Price Index m/m":record("Core PCE Price Index m/m",period,"pct_mom",float(m[2])*(-1 if m[1].lower()=="decreased" else 1))}
    return {}
def historical_reaction(row,now):
    release=timestamp(row["release_at_utc"])
    if not release or (now-release).total_seconds()<3600:return None
    t=int(release.timestamp())
    data=request("market/history-candles",{"instId":"BTC-USDT-SWAP","bar":"5m","after":str((t+3600)*1000),"limit":"20"})
    bars=[]
    for r in data:
        if len(r)<9 or r[8]!="1":continue
        stamp=int(r[0])
        if stamp%300000 or not (t-300)*1000<=stamp<(t+3600)*1000:continue
        bars.append(dict(t=stamp//1000,o=float(r[1]),h=float(r[2]),l=float(r[3]),c=float(r[4])))
    return btc_reaction(row,{"source":"OKX BTC-USDT-SWAP","status":"verified","timeframes":{"5m":{"status":"ok","bars":bars}}},now)
def macro(previous,now):
    prior=previous.get("macro_ledger",[])
    feed=read("BTC-report-feed.json");events=list((feed.get("economic_calendar") or {}).get("events") or [])
    for name in ("BTC-official-bls-fed-calendar-v1.json","BTC-official-bea-calendar-v1.json"):
        events.extend(read(name).get("events",[]))
    for k,t in BOOTSTRAP:events.append({"category":k,"release_at_utc":t,"classification":"official_published_schedule_only","source_url":HISTORICAL_RELEASES.get((k,t),"https://www.bls.gov/news.release/")})
    current=read("BTC-advisory-events-v1.json")
    rows=ledger(prior,events,current.get("forecasts",[]),now)
    candles=read("BTC-okx-futures-candles.json")
    for row in rows:
        t=timestamp(row["release_at_utc"])
        if t>now:continue
        # Persist an original release and observed reaction, never overwrite with revision.
        last=timestamp(row.get("last_actual_attempt_utc"))
        if row["category"] in VINTAGE_SPECS and not row["actuals"] and (now-t).days<=35 and (not last or (now-last).total_seconds()>=21600):
            row["last_actual_attempt_utc"]=now.isoformat()
            if row["category"] in BLS:
                try:row["actuals"]=bls_actual(fetch(archive_url(row)),row,now)
                except Exception as e:row["actual_error"]=type(e).__name__
            if row["category"]=="FOMC":
                url="https://www.federalreserve.gov/newsevents/pressreleases/monetary"+t.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")+"a.htm"
                try:row["actuals"]=fed_statement(fetch(url),row,now,url)
                except Exception as e:row["actual_error"]=type(e).__name__
            if row["category"] in ("GDP","PERSONAL_INCOME_PCE"):
                url=HISTORICAL_RELEASES.get((row["category"],row["release_at_utc"]))
                if url:
                    try:row["actuals"]=official_bea_actual(fetch(url),row,now,url)
                    except Exception as e:row["actual_error"]=type(e).__name__
            if not row["actuals"]:row["actuals"]=vintage_actual(row,now)
        if row["reaction"] is None or len(row["reaction"].get("windows",{}))<3:
            reaction=btc_reaction(row,candles,now)
            if len(reaction.get("windows",{}))>len((row["reaction"] or {}).get("windows",{})):row["reaction"]=reaction
            retry=timestamp(row.get("last_reaction_attempt_utc"))
            if (now-t).total_seconds()>=3600 and (now-t).days<=35 and len((row["reaction"] or {}).get("windows",{}))<3 and (not retry or (now-retry).total_seconds()>=21600):
                row["last_reaction_attempt_utc"]=now.isoformat()
                try:
                    recovered=historical_reaction(row,now)
                    if recovered and len(recovered.get("windows",{}))>len((row["reaction"] or {}).get("windows",{})):row["reaction"]=recovered
                except Exception as e:row["reaction_error"]=type(e).__name__
        for title,actual in row["actuals"].items():
            f=row["forecasts"].get(title,{})
            forecast=forecast_value(f.get("forecast"),actual["unit"])
            observed=timestamp(f.get("forecast_observed_at_utc"))
            # The same dated official event and exact named metric fix the period.
            actual["forecast_value"]=forecast if observed and observed<t else None
            actual["surprise"]=round(actual["value"]-forecast,6) if forecast is not None and observed and observed<t and actual.get("first_release_verified") is True else None
            actual["vintage_surprise_candidate"]=round(actual["value"]-forecast,6) if forecast is not None and observed and observed<t and actual.get("first_release_verified") is False else None
    return rows
def market_history(prior,now):
    doc=read("BTC-advisory-context-v1.json");b=doc.get("breadth") or {};s=doc.get("stablecoins") or {}
    history={x["day_utc"]:x for x in prior.get("daily_market_history",[]) if x.get("day_utc","")>=(now.date()-dt.timedelta(days=90)).isoformat()}
    # First valid daily snapshot is immutable to avoid moving the comparison baseline.
    stamps=[timestamp(x.get("asof_utc")) for x in [b,s.get("tether",{}),s.get("usd-coin",{})]]
    if b.get("status")=="observed" and all(t and 0<=(now-t).total_seconds()<=1800 for t in stamps):
        if all(num(s.get(k,{}).get("circulating_supply")) for k in ("tether","usd-coin")):
            day=now.date().isoformat()
            history.setdefault(day,{"day_utc":day,"observed_at_utc":now.isoformat(),"btc_d_pct":b["btc_d_pct"],
              "usdt_supply":s["tether"]["circulating_supply"],"usdc_supply":s["usd-coin"]["circulating_supply"]})
    return [history[k] for k in sorted(history)]
def main():
    now=dt.datetime.now(dt.timezone.utc);prev=read(OUTPUT.name)
    def collect(k):
        try:return k,cvd(json.loads(fetch(SOURCES[k])),k,now)
        except Exception as e:return k,{"status":"unavailable","source_url":SOURCES[k],"error":type(e).__name__}
    with ThreadPoolExecutor(max_workers=2) as pool:flow=dict(pool.map(collect,SOURCES))
    rows=macro(prev,now);hist=market_history(prev,now)
    liquidity=read("BTC-advisory-liquidations-v1.json").get("sources",{})
    levels=liquidity.get("swole_estimated_levels",{})
    # Link the complete original chart rather than guess proprietary encoded-grid semantics.
    visual={"source_url":"https://swolecharts.com/liquidation-heatmap/BTC","status":"original_provider_chart",
            "grid_status":liquidity.get("swole_estimated_heatmap",{}).get("status"),
            "image_url":"https://swolecharts.com/liquidation-heatmap/BTC.png",
            "model_zone_chart":{"status":levels.get("status"),"asof":levels.get("provider_as_of_epoch_s"),
                 "price":levels.get("price"),"zones":levels.get("levels",{})},"classification":"modeled_estimate"}
    changes={}
    if len(hist)>=2:
        a,b=hist[-2:]
        changes={"from":a["observed_at_utc"],"to":b["observed_at_utc"],
          "usdt_supply_change":b["usdt_supply"]-a["usdt_supply"],"usdc_supply_change":b["usdc_supply"]-a["usdc_supply"],
          "btc_d_change_pp":b["btc_d_pct"]-a["btc_d_pct"]}
    out={"classification":"advisory_only","generated_at_utc":now.isoformat(),"provider_cvd":flow,"macro_ledger":rows,
      "daily_market_history":hist,"daily_observed_change":changes,"liquidation_visual":visual,"trade_signal":None,
      "limitations":["Swole CVD is independent provider aggregation, not verified exchange completeness; directions only until unit contract confirmed.",
        "Original modeled heatmap displayed via provider image; grid base64 validated when fresh; normalized zones are a snapshot, not historical heatmap.",
        "Official BLS archived releases attempted; ALFRED release-date vintages are separately labeled, not certified first prints. GDP/FOMC forecast matching not assumed.",
        "Forecast not published before release cannot be reconstructed as known in advance. Missing reaction bars remain unknown."]}
    tmp=OUTPUT.with_suffix(".tmp");tmp.write_text(json.dumps(out,allow_nan=False));tmp.replace(OUTPUT)
    print("completion",json.dumps({"flow":{k:{x:y for x,y in v.items() if x!="windows"} for k,v in flow.items()},
       "actuals":[{"event":r["category"],"date":r["release_at_utc"],"metrics":{k:v["value"] for k,v in r["actuals"].items()},"reaction_windows":sorted((r["reaction"] or {}).get("windows",{})),"error":r.get("actual_error")} for r in rows if timestamp(r["release_at_utc"])<=now],
       "market_days":len(hist),"visual":visual["status"]}))
if __name__=="__main__":main()
