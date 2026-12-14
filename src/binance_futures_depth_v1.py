"""Official public Binance USD-M partial depth: bounded sampling, read-only.
Not a reconstructed full book, trade flow, CVD, or liquidation map.
"""
import json
import math
import time
from pathlib import Path
from src.binance_orderbook_v1 import parse_book

URL="wss://fstream.binance.com/public/ws/btcusdt@depth20@100ms"
CLASS="binance_usdm_partial_depth_sampled_v1"
OUT=Path("data/BTC-binance-futures-depth-v1.json")
def parse_event(row,received):
    if not isinstance(row,dict) or row.get("s")!="BTCUSDT" or row.get("e")!="depthUpdate":
        raise ValueError("wrong stream")
    if type(row.get("u")) is not int or row["u"]<=0:
        raise ValueError("invalid update id")
    if any(not isinstance(row.get(k),list) or len(row[k])!=20 for k in ("b","a")):
        raise ValueError("incomplete top20")
    data=parse_book({"lastUpdateId":row["u"],"E":row.get("E"),"bids":row["b"],"asks":row["a"]},
                    "futures",received,received)
    b=sum(q for p,q in data.pop("bids"))
    a=sum(q for p,q in data.pop("asks"))
    data.update(source=URL,coverage="top20_each_side_only",top20_bid_btc=b,top20_ask_btc=a,
                top20_imbalance=(b-a)/(b+a))
    data.pop("request_duration_ms",None)
    return data

def collect(connect=None):
    ws=None
    try:
        if connect is None:
            import websocket
            connect=websocket.create_connection
        ws=connect(URL,timeout=5)
        rows=[]
        deadline=time.monotonic()+7
        while len(rows)<3 and time.monotonic()<deadline:
            row=parse_event(json.loads(ws.recv()),time.time_ns()//1000000)
            if rows and (row["update_id"]<=rows[-1]["update_id"] or
                         row["exchange_event_ms"]<rows[-1]["exchange_event_ms"]):
                raise ValueError("nonmonotonic samples")
            rows.append(row)
        if len(rows)!=3:
            raise ValueError("insufficient samples")
        return {"classification":CLASS,"status":"verified_sample","source":URL,
                "sample_count":len(rows),"first_event_ms":rows[0]["exchange_event_ms"],
                "latest":rows[-1],"continuous_coverage":False,"trade_signal":None}
    except Exception as exc:
        return {"classification":CLASS,"status":"unavailable","source":URL,
                "error_type":type(exc).__name__,"http_status":getattr(exc,"status_code",None),
                "continuous_coverage":False,"trade_signal":None}
    finally:
        if ws is not None:
            try:ws.close()
            except Exception:pass

def fresh_sample(doc,asof_ms,max_age_ms=120000):
    if not isinstance(doc,dict) or doc.get("classification")!=CLASS or doc.get("source")!=URL or doc.get("status")!="verified_sample" or doc.get("trade_signal") is not None or doc.get("sample_count")!=3:
        return None
    row=doc.get("latest")
    if not isinstance(row,dict) or row.get("source")!=URL or row.get("coverage")!="top20_each_side_only" or row.get("levels")!={"bid":20,"ask":20}:
        return None
    event,receipt=row.get("exchange_event_ms"),row.get("received_ms")
    if type(event) is not int or type(receipt) is not int or not 0<=asof_ms-event<=max_age_ms or not 0<=asof_ms-receipt<=max_age_ms:
        return None
    b,a,i=(row.get(k) for k in ("top20_bid_btc","top20_ask_btc","top20_imbalance"))
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (b,a,i)) or b<=0 or a<=0 or abs(i-(b-a)/(b+a))>1e-8:
        return None
    return row

def report_view(doc,now_ms,max_age_ms=900000):
    row=fresh_sample(doc,now_ms,max_age_ms)
    if row is None:
        return {"status":"unavailable_or_stale","source":URL,"coverage":"top20_each_side_only"}
    return {**row,"sample_count":3,"continuous_coverage":False,
            "limitation":"Resting top20 levels only; cancelable orders; not traded volume, CVD or liquidation heatmap."}

def main():
    report=collect()
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    tmp.replace(OUT)
    row=report.get("latest",{})
    print("BINANCE_FUTURES_MONITOR",json.dumps({"status":report["status"],"samples":report.get("sample_count",0),"levels":row.get("levels"),"top20_bid_btc":row.get("top20_bid_btc"),"top20_ask_btc":row.get("top20_ask_btc"),"event_ms":row.get("exchange_event_ms"),"error":report.get("error_type"),"http_status":report.get("http_status")}),flush=True)
if __name__=="__main__":main()
