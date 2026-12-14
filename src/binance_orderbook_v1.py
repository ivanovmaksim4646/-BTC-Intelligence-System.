"""Read-only Binance BTCUSDT Spot and USD-M perpetual depth snapshots.
No keys, orders or live signal changes. REST samples are not a continuous book.
"""
import json
import math
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

URLS={
    "spot":"https://data-api.binance.vision/api/v3/depth?symbol=BTCUSDT&limit=1000",
    "futures":"https://fapi.binance.com/fapi/v1/depth?symbol=BTCUSDT&limit=1000",
}
BANDS=(10,25,50,100)
def parse_book(payload, market, started_ms, received_ms):
    if market not in URLS or not isinstance(payload,dict):
        raise ValueError("invalid market/response")
    if type(payload.get("lastUpdateId")) is not int or payload["lastUpdateId"]<=0:
        raise ValueError("missing update ID")
    if received_ms<started_ms or received_ms-started_ms>15000:
        raise ValueError("slow/invalid acquisition")
    event=payload.get("E")
    if market=="futures" and (type(event) is not int or not received_ms-15000<=event<=received_ms+2000):
        raise ValueError("stale/missing futures event time")
    def side(key,descending):
        raw=payload.get(key)
        if not isinstance(raw,list) or not 1<=len(raw)<=1000:
            raise ValueError("missing depth")
        if any(not isinstance(r,list) or len(r)!=2 for r in raw):
            raise ValueError("invalid price level")
        rows=[tuple(map(float,r)) for r in raw]
        if any(not math.isfinite(p) or not math.isfinite(q) or p<=0 or q<=0 for p,q in rows):
            raise ValueError("invalid depth quantities")
        if any((a[0]<=b[0] if descending else a[0]>=b[0]) for a,b in zip(rows,rows[1:])):
            raise ValueError("unsorted/duplicate levels")
        return rows
    bids,asks=side("bids",True),side("asks",False)
    if bids[0][0]>=asks[0][0]:
        raise ValueError("crossed book")
    mid=(bids[0][0]+asks[0][0])/2
    bands={}
    for bp in BANDS:
        lo,hi=mid*(1-bp/10000),mid*(1+bp/10000)
        b=sum(q for p,q in bids if p>=lo)
        a=sum(q for p,q in asks if p<=hi)
        complete=bids[-1][0]<=lo and asks[-1][0]>=hi
        bands[str(bp)]={"bid_btc":b,"ask_btc":a,"complete":complete,
                         "imbalance":(b-a)/(b+a) if complete and b+a else None}
    def walls(rows):
        return [{"price":p,"btc":q,"notional_usdt":p*q,
                 "distance_bps":abs(p/mid-1)*10000}
                for p,q in sorted(rows,key=lambda x:x[1],reverse=True)[:10]]
    return {"status":"verified_snapshot","market":market,"symbol":"BTCUSDT",
            "source":URLS[market],"received_ms":received_ms,
            "request_duration_ms":received_ms-started_ms,
            "exchange_event_ms":event if market=="futures" else None,
            "timestamp_quality":"exchange_event" if market=="futures" else "local_receipt_only",
            "update_id":payload["lastUpdateId"],"best_bid":bids[0][0],"best_ask":asks[0][0],
            "mid":mid,"spread_bps":(asks[0][0]-bids[0][0])/mid*10000,
            "levels":{"bid":len(bids),"ask":len(asks)},"bands_bps":bands,
            "largest_bid_levels":walls(bids),"largest_ask_levels":walls(asks),
            "bids":bids,"asks":asks}
def fetch_book(market, opener=urlopen):
    start=time.time_ns()//1000000
    with opener(Request(URLS[market],headers={"User-Agent":"BTC-Intelligence-Orderbook/1.0"}),timeout=12) as res:
        body=res.read(1000001)
    received=time.time_ns()//1000000
    if len(body)>1000000:
        raise ValueError("oversized response")
    return parse_book(json.loads(body),market,start,received)
def collect(fetcher=fetch_book, markets=tuple(URLS)):
    result={"classification":"public_rest_depth_snapshot_read_only",
            "symbol":"BTCUSDT","markets":{},"trade_signal":None}
    for market in markets:
        try:
            result["markets"][market]=fetcher(market)
        except HTTPError as exc:
            result["markets"][market]={"status":"unavailable","http_status":exc.code,
                                        "reason":"HTTP error; no alternate venue substitution"}
        except (URLError,OSError,ValueError,TypeError,KeyError,OverflowError) as exc:
            result["markets"][market]={"status":"unavailable","reason":type(exc).__name__+": "+str(exc)[:160]}
    return result
def report_context(fetcher=fetch_book):
    """Report-only Spot integration. Futures stays disabled after restricted probe.
    Compact snapshot, no continuous order book, execution or historical claims.
    """
    result=collect(fetcher,markets=("spot",))
    result["markets"]["futures"]={"status":"not_enabled","reason":"public futures depth access not verified on runner"}
    for row in result["markets"].values():
        row.pop("bids",None)
        row.pop("asks",None)
    result["limitation"]="Cancelable resting orders, not traded volume, CVD, or liquidation heatmap. Spot receipt time only; incomplete bands not comparable."
    return result

def main():
    report=collect()
    dest=Path("data/BTC-binance-orderbook-v1.json")
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=dest.with_suffix(".tmp")
    temp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    temp.replace(dest)
    for market,row in report["markets"].items():
        print("BINANCE_DEPTH",json.dumps({"market":market,**{k:v for k,v in row.items()
             if k not in ("bids","asks","largest_bid_levels","largest_ask_levels")}}),flush=True)
if __name__=="__main__":
    main()
