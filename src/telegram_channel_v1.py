"""Independent private-channel delivery. Paper only; no ordinary WATCH or repeats."""
import datetime as dt
import os
import re
from pathlib import Path
from src.telegram_delivery_v1 import paper_candidate, candidate, load, save, send

DATA=Path("data")
STATE=Path("state/telegram-channel-v1.json")

def valid_destination(channel, personal):
    return bool(re.fullmatch(r"-100[0-9]+",channel) and personal and channel!=personal)

def deliver(rows,feed,state,now,post,persist):
    ids=state.setdefault("paper_ids",[])
    if not isinstance(ids,list):raise ValueError("invalid_state")
    for row in rows:
        item=paper_candidate(row,now)
        if item and item["id"] not in ids:
            post(item["text"])
            ids.append(item["id"])
            persist(state)
    if feed is None:return
    item=candidate(feed,now)
    if item is None:
        o=feed.get("okx_spot_persistence") or {}
        end=o.get("end_ms")
        if (o.get("source")=="OKX BTC-USDT" and o.get("status")=="observed"
            and o.get("direction") is None and type(end) is int
            and 0<=now.timestamp()*1000-end<=420000 and end>state.get("end_ms",0)):
            state.update(direction=None,end_ms=end)
            persist(state)
        return
    if item["end_ms"]<=state.get("end_ms",0):return
    if state.get("source")==item["source"] and state.get("direction")==item["direction"]:return
    post(item["text"])
    state.update(source=item["source"],direction=item["direction"],end_ms=item["end_ms"])
    persist(state)

def main():
    token=os.environ.get("BTC_TELEGRAM_BOT_TOKEN","")
    channel=os.environ.get("BTC_TELEGRAM_CHANNEL_ID","")
    personal=os.environ.get("BTC_TELEGRAM_CHAT_ID","")
    if not token or not valid_destination(channel,personal):
        print("Private channel disabled or destination not independently configured")
        return
    try:
        state=load(STATE) if STATE.exists() else {}
        if not isinstance(state,dict):raise ValueError("invalid_state")
        rows=load(DATA/"BTC-forward-paper-journal-v1.json") if os.environ.get("BTC_TELEGRAM_PAPER_READY")=="1" else []
        feed=load(DATA/"BTC-report-feed.json") if os.environ.get("BTC_TELEGRAM_WATCH_READY")=="1" else None
        if not isinstance(rows,list):raise ValueError("invalid_journal")
        if feed is not None and not isinstance(feed,dict):raise ValueError("invalid_feed")
        deliver(rows,feed,state,dt.datetime.now(dt.timezone.utc),
                lambda message:send(token,channel,message),
                lambda doc:save(STATE,doc))
        print("Private channel delivery pass; handset receipt unverified")
    except Exception as exc:
        print("Private channel delivery failed:",type(exc).__name__)
        raise SystemExit(1) from None

if __name__=="__main__":main()
