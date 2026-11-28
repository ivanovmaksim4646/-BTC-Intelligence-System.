"""Bounded historical OKX archive-vs-candle audit. Never modifies live flow or signals."""
import csv, datetime as dt, hashlib, io, json, zipfile
from decimal import Decimal
from pathlib import Path
from urllib.request import Request,urlopen
from concurrent.futures import ThreadPoolExecutor
from src.okx_rest_pagination_probe import request
from src.okx_flow_reconcile import decimal, M5, INSTRUMENTS
OUT=Path("data/BTC-okx-archive-audit-v1.json")
MAX_ZIP=100_000_000
MAX_CSV=700_000_000
def archive_day(now):
    return (now-dt.timedelta(hours=48)+dt.timedelta(hours=8)).date()-dt.timedelta(days=1)
def bounds(day):
    start=dt.datetime.combine(day,dt.time(),tzinfo=dt.timezone(dt.timedelta(hours=8)))
    return int(start.timestamp()*1000),int((start+dt.timedelta(days=1)).timestamp()*1000)
def url_for(inst,day):
    if inst not in INSTRUMENTS:raise ValueError("invalid instrument")
    return "https://static.okx.com/cdn/okex/traderecords/trades/daily/"+day.strftime("%Y%m%d")+"/"+inst+"-trades-"+day.isoformat()+".zip"
def aggregate_archive(stream,inst,lo,hi):
    reader=csv.reader(stream)
    cols=[x.strip().split("/")[0].lower() for x in next(reader)]
    required={"trade_id","side","size","price","created_time"}
    if not required<=set(cols) or len(cols)!=len(set(cols)):raise ValueError("archive_schema")
    pos={x:cols.index(x) for x in required}
    symbol=cols.index("instrument_name") if "instrument_name" in cols else None
    ids=set();bins={};last=None;direction=None;jumps=0;count=0
    for row in reader:
        if len(row)!=len(cols):raise ValueError("archive_row_width")
        if symbol is not None and row[symbol]!=inst:raise ValueError("archive_instrument_mismatch")
        trade=int(row[pos["trade_id"]]);stamp=int(row[pos["created_time"]])
        side=row[pos["side"]].lower();qty=decimal(row[pos["size"]]);px=decimal(row[pos["price"]])
        if trade<=0 or trade in ids or not lo<=stamp<hi or side not in ("buy","sell") or qty<=0 or px<=0:raise ValueError("invalid_or_duplicate_archive_trade")
        ids.add(trade);count+=1
        if count>6_000_000:raise ValueError("bounded_archive_capacity")
        if last is not None:
            move=trade-last
            if direction is None:direction=1 if move>0 else -1
            if move*direction<=0:raise ValueError("archive_order")
            if abs(move)>1:jumps+=1
        last=trade
        start=stamp//M5*M5
        b=bins.setdefault(start,[Decimal(0),Decimal(0),0])
        b[0 if side=="buy" else 1]+=qty;b[2]+=1
    if not count:raise ValueError("empty_archive")
    return bins,count,jumps
# Spot CSV contains sub-satoshi serialization residues (observed up to 3e-17 BTC).
# Only normalize values that are already on the 8-decimal lattice within 1e-12 BTC.
# Never apply this to SWAP, and never accept a difference of even one satoshi.
SPOT_GRID=Decimal("0.00000001")
SPOT_RESIDUE=Decimal("0.000000000001")
def normalized_spot(x):
    q=x.quantize(SPOT_GRID)
    return q if abs(x-q)<=SPOT_RESIDUE else x
def compare(bins,candles,live,inst,lo,hi):
    rows=[];verified=0;matched=0;conflicts=0;overlap=0;sum_delta=Decimal(0);diffs=[];samples=[];exact=0;precision=0
    for t in range(lo,hi,M5):
        row={"start_ms":t,"end_ms":t+M5,"archive_native_delta":None,"archive_native_volume":None,"volume_match":False,"live_match":None}
        if t in bins and t in candles:
            buy,sell,n=bins[t];v=buy+sell;d=buy-sell
            diff=v-candles[t]
            row["archive_native_volume_observed"]=str(v)
            row["candle_native_volume"]=str(candles[t])
            row["volume_difference_native"]=str(diff)
            if diff:
                diffs.append(diff)
                if len(samples)<5:samples.append({"start_ms":t,"archive":str(v),"candle":str(candles[t]),"difference":str(diff)})
            match_exact=v==candles[t]
            nb,ns=(normalized_spot(buy),normalized_spot(sell)) if inst=="BTC-USDT" else (buy,sell)
            if match_exact and nb+ns!=v:nb,ns=buy,sell
            match_precision=(inst=="BTC-USDT" and abs(diff)<=SPOT_RESIDUE and nb+ns==candles[t])
            if match_exact or match_precision:
                exact+=int(match_exact);precision+=int(not match_exact)
                verified+=1;sum_delta+=nb-ns;row.update(archive_native_delta=str(nb-ns),archive_native_volume=str(nb+ns),volume_match=True,volume_match_mode="exact" if match_exact else "spot_serialization_residue",trade_count=n)
                old=live.get((inst,t))
                if old is not None:
                    overlap+=1
                    try:match=decimal(old["observed_buy_native"])==nb and decimal(old["observed_sell_native"])==ns
                    except (KeyError,ValueError):match=False
                    row["live_match"]=match
                    matched+=int(match);conflicts+=int(not match)
        rows.append(row)
    full=verified==(hi-lo)//M5
    return {"status":("archive_volume_verified_at_reported_precision" if precision else "archive_volume_verified") if full else "archive_partial_or_mismatch","required_m5":(hi-lo)//M5,
       "verified_m5":verified,"exact_m5":exact,"spot_precision_m5":precision,"spot_residue_limit_btc":str(SPOT_RESIDUE),"live_overlap":overlap,"live_matching":matched,"live_conflicts":conflicts,
       "daily_native_cvd":str(sum_delta) if full else None,"native_unit":"BTC" if inst=="BTC-USDT" else "contracts",
       "classification":"historical_exchange_archive_reconciled_not_live_sequence_certified","rows":rows,
       "nonzero_volume_differences":len(diffs),"max_abs_difference_native":str(max(map(abs,diffs),default=Decimal(0))),
       "sum_abs_difference_native":str(sum(map(abs,diffs),Decimal(0))),"diff_samples":samples}
def collect(inst,day,live):
    lo,hi=bounds(day);url=url_for(inst,day)
    try:
        with urlopen(Request(url,headers={"User-Agent":"BTC-Intelligence-archive-audit/1.0"}),timeout=30) as resp:
            raw=resp.read(MAX_ZIP+1)
        if len(raw)>MAX_ZIP:raise ValueError("archive_zip_capacity")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files=[f for f in z.infolist() if f.filename.lower().endswith(".csv")]
            if len(files)!=1 or files[0].file_size>MAX_CSV:raise ValueError("archive_file_schema")
            with z.open(files[0]) as f:bins,count,jumps=aggregate_archive(io.TextIOWrapper(f,encoding="utf-8-sig"),inst,lo,hi)
        candles={};after=hi
        for _ in range(4):
            items=request("market/history-candles",{"instId":inst,"bar":"5m","after":str(after),"limit":"100"})
            if not items:break
            stamps=[]
            for row in items:
                stamp=int(row[0]);stamps.append(stamp)
                if lo<=stamp<hi and stamp%M5==0 and str(row[8])=="1":
                    value=decimal(row[5])
                    if value<0 or (stamp in candles and candles[stamp]!=value):raise ValueError("candle_conflict")
                    candles[stamp]=value
            next_after=min(stamps)
            if next_after>=after:raise ValueError("candle_pagination")
            after=next_after
            if after<=lo:break
        return dict(compare(bins,candles,live,inst,lo,hi),source_url=url,sha256=hashlib.sha256(raw).hexdigest(),
                    archive_trades=count,trade_id_jumps=jumps,candle_count=len(candles))
    except Exception as e:return {"status":"unavailable","source_url":url,"error":type(e).__name__+": "+str(e)[:160]}
def main():
    now=dt.datetime.now(dt.timezone.utc);day=archive_day(now)
    old=json.loads(Path("data/BTC-okx-reconciled-m5-history.json").read_text())
    live={(r["instrument"],r["start_ms"]):r for r in old if r.get("volume_reconciled") is True}
    with ThreadPoolExecutor(max_workers=2) as pool:
        out=dict(zip(INSTRUMENTS,pool.map(lambda i:collect(i,day,live),INSTRUMENTS)))
    doc={"generated_at_utc":now.isoformat(),"archive_day_utc_plus8":str(day),"classification":"advisory_only",
         "instruments":out,"trade_signal":None,"live_sequence_certified":False}
    tmp=OUT.with_suffix(".tmp");tmp.write_text(json.dumps(doc,allow_nan=False));tmp.replace(OUT)
    print("archive audit",json.dumps({k:{x:y for x,y in v.items() if x!="rows"} for k,v in out.items()}))
if __name__=="__main__":main()
