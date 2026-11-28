"""One-off four-hour OKX trades-all audit. No production writes or orders."""
import asyncio,json,time
from decimal import Decimal
from pathlib import Path
from src.okx_flow_reconcile import M5,INSTRUMENTS,aggregate,reconcile
from src.okx_rest_pagination_probe import request
OUT=Path("data/BTC-okx-ws-four-hour-audit.json")
N=48

class Capture:
    def __init__(self,start,n=N):
        self.start=start;self.end=start+n*M5;self.n=n
        self.rows={};self.first={};self.last={};self.seen={}
        self.duplicates=0
    def add(self,r):
        i=r["instId"];t=int(r["ts"]);s=r["side"];v=Decimal(r["sz"]);tid=str(r["tradeId"])
        if i not in INSTRUMENTS or s not in ("buy","sell") or not v.is_finite() or v<=0 or not tid:raise ValueError("invalid trade")
        self.first[i]=min(t,self.first.get(i,t));self.last[i]=max(t,self.last.get(i,t))
        if not self.start<=t<self.end:return
        key=(i,t//M5*M5)
        ids=self.seen.setdefault(key,{})
        fingerprint=(t,s,v)
        if tid in ids:
            if ids[tid]!=fingerprint:raise ValueError("conflicting duplicate")
            self.duplicates+=1;return
        ids[tid]=fingerprint
        a=self.rows.setdefault(key,{"buy":Decimal(0),"sell":Decimal(0),"records":0})
        a[s]+=v;a["records"]+=1
    def observations(self,start):
        for i in INSTRUMENTS:
            a=self.rows.get((i,start),{"buy":Decimal(0),"sell":Decimal(0),"records":0})
            yield dict(instrument=i,start_ms=start,end_ms=start+M5,records=a["records"],
                both_time_boundaries_observed=self.first.get(i,start)>=0 and self.first.get(i,start)<start and self.last.get(i,0)>=start+M5,
                observed_buy_native=str(a["buy"]),observed_sell_native=str(a["sell"]),observed_delta_native=str(a["buy"]-a["sell"]),
                unit="contracts" if i.endswith("SWAP") else "BTC",completeness_verified=False,
                complete_delta_btc=None,complete_cvd_btc=None,provenance="okx_trades_all_websocket")
    def release(self,start):
        for i in INSTRUMENTS:self.seen.pop((i,start),None);self.rows.pop((i,start),None)

def audit(rows,start,n,disconnected=False):
    end=start+n*M5
    windows={i:aggregate(rows,end,i) for i in INSTRUMENTS}
    full=not disconnected and all(w["4h"]["reconciled_m5"]==48 for w in windows.values()) and n==48
    return dict(classification="websocket_volume_reconciled_audit_not_sequence_certified",start_ms=start,end_ms=end,
                expected_buckets_per_market=n,completed_buckets=len(rows),disconnected=disconnected,
                full_four_hour_volume_reconciled=full,windows=windows,rows=rows,trade_signal=None)
def save(d):
    OUT.parent.mkdir(exist_ok=True)
    p=OUT.with_suffix(".tmp");p.write_text(json.dumps(d,indent=2));p.replace(OUT)

async def run():
    import websockets
    start=(int(time.time()*1000)//M5+1)*M5
    if start-int(time.time()*1000)<30000:start+=M5
    c=Capture(start);ack=set();rows=[];failure=None
    meta=await asyncio.to_thread(request,"public/instruments",{"instType":"SWAP","instId":"BTC-USDT-SWAP"})
    async def finalize(k):
        # Wait 25 seconds for late arrivals and confirmed exchange candle.
        await asyncio.sleep(max(0,(k+M5+25000-time.time()*1000)/1000))
        for r in c.observations(k):
            i=r["instrument"]
            candles=await asyncio.to_thread(request,"market/candles",{"instId":i,"bar":"5m","limit":"10"})
            rows.append(reconcile(r,candles,meta if i.endswith("SWAP") else []))
        c.release(k)
        save(audit(rows,start,N))
        print("M5",k+M5,[(r["instrument"],r["volume_reconciled"]) for r in rows[-2:]],flush=True)
    async def reconcile_all():
        for k in range(start,c.end,M5):await finalize(k)
    async def receive(ws):
        while time.time()*1000<c.end+30000:
            try: raw=await asyncio.wait_for(ws.recv(),timeout=15)
            except asyncio.TimeoutError:
                await ws.send("ping")
                try:raw=await asyncio.wait_for(ws.recv(),timeout=10)
                except asyncio.TimeoutError:raise RuntimeError("no websocket response")
            if raw=="pong":continue
            m=json.loads(raw)
            if m.get("event") in ("error","notice"):raise RuntimeError(str(m.get("event")))
            if m.get("event")=="subscribe":
                if time.time()*1000>=start:raise RuntimeError("late subscription")
                ack.add(m["arg"]["instId"]);continue
            if m.get("arg",{}).get("channel")=="trades-all":
                for r in m.get("data",[]):c.add(r)
        if ack!=set(INSTRUMENTS):raise RuntimeError("missing acknowledgement")
    try:
        async with websockets.connect("wss://ws.okx.com:443/ws/v5/business",open_timeout=20,max_size=2**22) as ws:
            await ws.send(json.dumps({"op":"subscribe","args":[{"channel":"trades-all","instId":i} for i in INSTRUMENTS]}))
            async with asyncio.TaskGroup() as tg:
                tg.create_task(receive(ws));tg.create_task(reconcile_all())
    except Exception as e:
        failure=type(e).__name__
    d=audit(rows,start,N,disconnected=failure is not None)
    d.update(error=failure,duplicate_messages=c.duplicates);save(d)
    print(json.dumps({k:v for k,v in d.items() if k!="rows"}),flush=True)
    if not d["full_four_hour_volume_reconciled"]:raise RuntimeError("four hour audit incomplete")
if __name__=="__main__":asyncio.run(run())
