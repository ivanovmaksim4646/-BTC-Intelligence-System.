"""Optional Telegram delivery adapter. No trading, no credentials in files."""
from __future__ import annotations
import datetime as dt
import json
import os
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STATE = ROOT / "state" / "telegram-delivery-v1.json"
MAX_AGE = 900
# Conservative provisional notification thresholds, not trading filters.
ANOMALY_PRESSURE = .40
ANOMALY_MULTIPLE = 3
ANOMALY_MIN_BTC = 20

def stamp(value):
    try:
        x = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return x if x.utcoffset() is not None else None
    except (AttributeError, TypeError, ValueError):
        return None

def flow_context(feed, instrument, key, end):
    """Same-venue, same-end reconciled rolling window only."""
    import math
    flow=feed.get("okx_reconciled_flow") or {}
    if flow.get("classification")!="volume_reconciled_rest_research_only" or flow.get("end_ms")!=end:
        return None
    doc=(flow.get("instruments") or {}).get(instrument) or {}
    row=(doc.get("rolling_windows") or {}).get(key) or {}
    count={"15m":3,"1h":12,"4h":48}[key]
    if (row.get("coverage")!="volume_reconciled_not_sequence_certified"
        or row.get("end_ms")!=end or row.get("start_ms")!=end-count*300000
        or row.get("reconciled_m5")!=count or row.get("required_m5")!=count):
        return None
    try:
        d=float(row["delta_btc_reconciled"]);v=float(row["volume_btc_reconciled"])
    except (ValueError,TypeError,KeyError,OverflowError):
        return None
    if not math.isfinite(d) or not math.isfinite(v) or v<=0 or abs(d)>v:
        return None
    return d,d/v

def watch_summary(feed,blocks,end,sign,aligned):
    """Explain local pressure, larger context and futures without changing trade gates."""
    spot_h1=flow_context(feed,"BTC-USDT","1h",end)
    spot_h4=flow_context(feed,"BTC-USDT","4h",end)
    fut15=flow_context(feed,"BTC-USDT-SWAP","15m",end)
    fut1=flow_context(feed,"BTC-USDT-SWAP","1h",end)
    def direction(row):
        return 0 if row is None or abs(row[1])<=.1 else 1 if row[1]>0 else -1
    def fmt(row):
        return "н/д" if row is None else f"{row[0]:+.1f}"
    h1=direction(spot_h1);h4=direction(spot_h4)
    if not aligned:
        conclusion="Ціна проти потоку: можлива дивергенція."
    elif h1==-sign:
        conclusion="Проти H1 потоку."
    elif h4==-sign:
        conclusion="Проти H4 потоку."
    elif h1==sign and h4==sign:
        conclusion="Потік узгоджений."
    elif spot_h4 is None or spot_h1 is None:
        conclusion="Контекст неповний."
    else:
        conclusion="Локальний тиск."
    dirs=(direction(fut15),direction(fut1))
    if fut15 is None or fut1 is None:
        agreement="неповні дані"
    elif dirs==(sign,sign):
        agreement="узгоджені"
    elif -sign in dirs:
        agreement="розбіжність"
    else:
        agreement="слабкий/змішаний тиск"
    return (f"Spot Δ BTC: M15 {blocks[-1]['delta_btc']:+.2f} ({blocks[-1]['pressure']:+.0%}), "
            f"H1 {fmt(spot_h1)}, H4 {fmt(spot_h4)}\n"
            f"Futures Δ BTC: M15 {fmt(fut15)}, H1 {fmt(fut1)} — {agreement}.\n"
            f"{conclusion}")

def session_structure_candidate(feed, now):
    """Closed M15 sweep/shift setup, weekdays only; no order."""
    from src.okx_m15_structural_gate import session_monitoring_enabled
    if not session_monitoring_enabled(now):return None
    import math
    from zoneinfo import ZoneInfo
    chart=feed.get("chart_snapshot") or {}
    collected=stamp(chart.get("collected_at_utc"))
    if (chart.get("status")!="verified_subset" or chart.get("source")!="OKX BTC-USDT-SWAP"
        or not collected or not 0<=(now-collected).total_seconds()<=MAX_AGE):
        return None
    bars=((chart.get("timeframes") or {}).get("15m") or {}).get("bars")
    if not isinstance(bars,list) or len(bars)<24:return None
    for i,b in enumerate(bars):
        if (not isinstance(b,dict) or type(b.get("t")) is not int or b["t"]%900
            or b["t"]+900>min(now.timestamp(),collected.timestamp())
            or any(type(b.get(k)) not in (int,float) or not math.isfinite(b[k]) for k in ("o","h","l","c"))
            or not 0<b["l"]<=min(b["o"],b["c"])<=max(b["o"],b["c"])<=b["h"]
            or (i and b["t"]-bars[i-1]["t"]!=900)):
            return None
    from src.okx_m15_structural_gate import session_sweep_events
    events=session_sweep_events(bars,now)
    if not events:return None
    e=max(events,key=lambda x:x["event_close"])
    side=e["direction"].upper()
    stage=e["stage"]
    label=("WATCH " if stage=="sweep" else "SETUP ")+side
    clock=dt.datetime.fromtimestamp(e["event_close"],dt.timezone.utc).astimezone(ZoneInfo("Europe/Warsaw")).strftime("%d.%m %H:%M")
    detail=f"Asia {'High' if side=='SHORT' else 'Low'} {e['asia_level']:,.2f} → {e['head']:,.2f}"
    if stage!="sweep":detail+=f" | M15 Shift {e['neckline']:,.2f}"
    if e["fvg"]:detail+=f"\nFVG {e['fvg'][0]:,.2f}–{e['fvg'][1]:,.2f}"
    return {"source":"OKX Futures structural","direction":label,"end_ms":e["event_close"]*1000,
            "episode_id":f"{e['direction']}:{e['head_open']}:{stage}",
            "text":f"📊 BTC | {label} • {clock} PL\n{detail}"}


def candidate(feed, now):
    """Emit fresh experimental observations, never a paper entry."""
    if not isinstance(feed, dict):
        return None
    generated = stamp(feed.get("generated_at_utc"))
    if not generated or not 0 <= (now-generated).total_seconds() <= MAX_AGE:
        return None
    # Structural WATCH/SETUP stays in the report; only exceptional flow is pushed.
    okx = feed.get("okx_spot_persistence") or {}
    end = okx.get("end_ms")
    direction = okx.get("direction")
    blocks = okx.get("blocks")
    if (okx.get("source") == "OKX BTC-USDT" and okx.get("status") == "observed"
        and okx.get("coverage") == "volume_reconciled_not_sequence_certified"
        and direction in ("WATCH LONG", "WATCH SHORT") and type(end) is int
        and end % 300000 == 0 and 0 <= now.timestamp()*1000-end <= 420000
        and isinstance(blocks, list) and len(blocks) == 4):
        sign = 1 if direction == "WATCH LONG" else -1
        import math
        for i, block in enumerate(blocks):
            if (not isinstance(block,dict) or block.get("end_ms") != end-(3-i)*900000
                or any(type(block.get(k)) not in (int,float) or not math.isfinite(block[k])
                       for k in ("pressure","delta_btc","price_return"))
                or abs(block["pressure"])>1):
                return None
        baseline = max(abs(b["delta_btc"]) for b in blocks[:2])
        floor = max(ANOMALY_MIN_BTC, ANOMALY_MULTIPLE * baseline)
        if not all(sign*b["pressure"] >= ANOMALY_PRESSURE and sign*b["delta_btc"] >= floor
                   for b in blocks[-2:]):
            return None
        aligned = all(sign*b["price_return"]>0 for b in blocks[-2:])
        local = dt.datetime.fromtimestamp(end/1000,dt.timezone.utc)
        from zoneinfo import ZoneInfo
        clock = local.astimezone(ZoneInfo("Europe/Warsaw")).strftime("%d.%m %H:%M")
        direction = ("FLOW BUY" if sign == 1 else "FLOW SELL") + (" ANOMALY" if aligned else " DIVERGENCE ANOMALY")
        detail = "ціна проти потоку" if not aligned else "ціна узгоджена з потоком"
        return {"source":"OKX Spot","direction":direction,"end_ms":end,
                "text":f"⚠️ BTC | {direction} • {clock} PL\nSpot M15 Δ {blocks[-1]['delta_btc']:+.1f} BTC ({blocks[-1]['pressure']:+.0%}); {detail}."}
    return None

def blocked_structural_candidate(gate, now, rows=()):
    """One exceptional, confirmed POI+M15 shift with a concrete risk-blocked
    local entry zone. Informational only: never a PAPER entry or an order."""
    import math
    from zoneinfo import ZoneInfo
    if not isinstance(gate,dict) or gate.get("source")!="OKX BTC-USDT-SWAP" or gate.get("classification")!="independently_reconstructed_okx_paper_hypotheses":
        return None
    generated=stamp(gate.get("generated_at_utc"))
    close=(gate.get("diagnostics") or {}).get("latest_m5_close_s")
    if not generated or not 0<=(now-generated).total_seconds()<=420 or type(close) is not int or close%300 or not 0<=now.timestamp()-close<=420:
        return None
    structural=gate.get("m15_structural_gate") or {}
    if structural.get("status")!="observed":return None
    reasons={"entry_inside_opposing_poi":"протилежна POI на вході",
             "shift_inside_fta":"Shift у FTA","net_rr_below_two":"RR < 1:2",
             "no_verified_final_liquidity":"немає підтвердженої цілі",
             "no_verified_target":"немає підтвердженої цілі"}
    out=[]
    for q in structural.get("shifts",[]):
        shift=q.get("shift_close");d=q.get("direction")
        if d not in ("long","short") or q.get("status")!="setup_observed" or type(shift) is not int or shift%900 or not 0<=close-shift<900:
            continue
        if not any(z.get("htf") in ("1h","4h") for z in q.get("poi_matches",[])):continue
        episode=f"{d}:m15:{shift}"
        if any(isinstance(row,dict) and row.get("episode_id")==episode for row in rows):continue
        plans=[p for p in gate.get("structural_research",[]) if isinstance(p,dict) and p.get("episode_id")==episode and p.get("entry_close_utc")==close]
        if any(p.get("status")=="paper_candidate" for p in plans):continue
        for p in plans:
            lo,hi=p.get("poi_low"),p.get("poi_high")
            available=p.get("poi_available_at")
            if (p.get("status")!="withheld" or p.get("model")!="MTF_POI_QM_M15" or p.get("htf")!="15m"
                or p.get("venue_candle_close_verified") is not True or p.get("reason") not in reasons
                or p.get("poi_kind") not in ("IFVG","FVG","OB") or type(available) is not int or available>close
                or not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in (lo,hi,q.get("neckline"))) or lo>=hi):continue
            clock=dt.datetime.fromtimestamp(shift,dt.timezone.utc).astimezone(ZoneInfo("Europe/Warsaw")).strftime("%H:%M")
            message=(f"⚠️ BTC {d.upper()} | M15 Shift {q['neckline']:,.1f} • {clock} PL\n"
                     f"M15 {p['poi_kind']} {lo:,.1f}–{hi:,.1f}\n"
                     f"PAPER відхилено: {reasons[p['reason']]}.")
            out.append((shift,p["poi_kind"]=="IFVG",{"episode_id":episode,"end_ms":shift*1000,"text":message}))
    return max(out,key=lambda item:item[:2])[2] if out else None

def paper_candidate(row, now):
    """Only prospectively admitted, structurally active pending simulations."""
    import math
    if not isinstance(row,dict) or row.get("source")!="OKX BTC-USDT-SWAP" or row.get("paper_only") is not True or row.get("status")!="pending":
        return None
    d=row.get("direction"); ident=row.get("id")
    issued=stamp(row.get("issued_at_utc"))
    if d not in ("long","short") or not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{24}",ident) or not issued or not 0<=(now-issued).total_seconds()<=420:
        return None
    start=row.get("eligible_from")
    if type(start) is not int or start%300 or not 0<start-issued.timestamp()<=300 or row.get("pending_policy")!="structure_v1":
        return None
    e,s,t,c=(row.get(k) for k in ("entry","stop_loss","take_profit","cost_bps"))
    if not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in (e,s,t,c)):
        return None
    if not (s<e<t if d=="long" else t<e<s):
        return None
    cost=e*c/10000
    rr=(abs(t-e)-cost)/(abs(e-s)+cost)
    if rr<2:
        return None
    marker="🟢" if d=="long" else "🔴"
    text=f"🚨 {marker} BTC PAPER {d.upper()}\n\nEntry {e:,.2f}\nSL {s:,.2f} | TP {t:,.2f}\nRR 1:{rr:.2f} net\nЛіміт до інвалідації"
    try:
        from src.paper_signal_context_v1 import format_snapshot
        text+=format_snapshot(row.get("signal_context"))
    except Exception:
        text+="\nКонтекст: недоступний"
    return {"id":ident,"text":text}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def save(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)

def send(token, chat_id, message, opener=urlopen, *, silent=False):
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token) or not re.fullmatch(r"-?[0-9]+",chat_id):
        raise ValueError("invalid_credentials_format")
    payload={"chat_id":chat_id,"text":message,"disable_notification":silent}
    # HTML is generated only for our own PAPER notifications; escape all content.
    if any(line.startswith(("🚨 🟢 BTC PAPER ","🚨 🔴 BTC PAPER ")) for line in message.splitlines()):
        from html import escape
        bold_prefixes=("🚨 ","Entry ","SL ","RR ","✅ За:","⚠️ Проти:","Δ M5")
        payload["text"]="\n".join("<b>"+escape(line)+"</b>" if line.startswith(bold_prefixes) else escape(line) for line in message.split("\n"))
        payload["parse_mode"]="HTML"
    req=Request("https://api.telegram.org/bot"+token+"/sendMessage",
                data=json.dumps(payload).encode(),
                headers={"Content-Type":"application/json"},method="POST")
    with opener(req,timeout=10) as response:
        payload=json.load(response)
    if payload.get("ok") is not True or type((payload.get("result") or {}).get("message_id")) is not int:
        raise ValueError("provider_not_confirmed")
    return payload["result"]["message_id"]

def main():
    if os.environ.get("BTC_TELEGRAM_ENABLED")!="1":
        print("Telegram disabled; no request")
        return
    token=os.environ.get("BTC_TELEGRAM_BOT_TOKEN","")
    chat=os.environ.get("BTC_TELEGRAM_CHAT_ID","")
    if not token or not chat:
        print("Telegram not configured; no request")
        return
    now=dt.datetime.now(dt.timezone.utc)
    try:
        previous=load(STATE) if STATE.exists() else {}
        if not isinstance(previous,dict):
            raise ValueError("invalid_state")
        paper_ids=previous.setdefault("paper_ids",[])
        repeat_pending=previous.setdefault("paper_repeat_pending",[])
        if not isinstance(paper_ids,list) or not isinstance(repeat_pending,list):
            raise ValueError("invalid_state")
        rows=[]
        if os.environ.get("BTC_TELEGRAM_PAPER_READY")=="1":
            rows=load(DATA/"BTC-forward-paper-journal-v1.json")
            if not isinstance(rows,list):
                raise ValueError("invalid_journal")
            for row in rows:
                paper=paper_candidate(row,now)
                if paper and paper["id"] not in paper_ids:
                    message_id=send(token,chat,paper["text"])
                    paper_ids.append(paper["id"])
                    repeat_pending.append(paper["id"])
                    previous["last_paper_message_id"]=message_id
                    previous["accepted_at_utc"]=now.isoformat()
                    save(STATE,previous)
                    print("Telegram API accepted PAPER message; handset receipt unverified")
                if paper and paper["id"] in repeat_pending:
                    time.sleep(5)
                    reminder=send(token,chat,"🚨 ПОВТОР СИГНАЛУ\n"+paper["text"])
                    repeat_pending.remove(paper["id"])
                    previous["last_paper_repeat_message_id"]=reminder
                    save(STATE,previous)
                    print("Telegram API accepted PAPER reminder; handset receipt unverified")
        if os.environ.get("BTC_TELEGRAM_WATCH_READY")!="1":
            return
        feed=load(DATA/"BTC-report-feed.json")
        # Exceptional confirmed structure with a concrete blocked entry zone:
        # single alert per episode; ordinary WATCH still suppressed.
        gate_path=DATA/"BTC-okx-entry-evidence-gate-v1.json"
        if os.environ.get("BTC_TELEGRAM_PAPER_READY")=="1" and gate_path.exists():
            blocked=blocked_structural_candidate(load(gate_path),now,rows)
            if blocked:
                episodes=previous.get("blocked_structural_episode_ids",[])
                if not isinstance(episodes,list):raise ValueError("invalid_state")
                if blocked["episode_id"] not in episodes and blocked["end_ms"]>previous.get("blocked_structural_end_ms",0):
                    message_id=send(token,chat,blocked["text"])
                    previous.update(blocked_structural_episode_ids=(episodes+[blocked["episode_id"]])[-64:],
                                    blocked_structural_end_ms=blocked["end_ms"],blocked_structural_message_id=message_id,
                                    accepted_at_utc=now.isoformat())
                    save(STATE,previous)
                    print("Telegram API accepted risk-blocked structural setup; handset receipt unverified")
        item=candidate(feed,now)
        if item is None:
            # Only a fresh, explicit neutral observation resets the episode.
            o=feed.get("okx_spot_persistence") or {}
            end=o.get("end_ms")
            if (o.get("source")=="OKX BTC-USDT" and o.get("status")=="observed"
                and o.get("direction") is None and type(end) is int
                and 0<=now.timestamp()*1000-end<=420000 and end>previous.get("end_ms",0)):
                previous.update(direction=None,end_ms=end)
                save(STATE,previous)
            print("No fresh validated WATCH")
            return
        # Separate structural episode dedup from flow timestamps: a more recent
        # Spot observation must not suppress a still-fresh M15 structural event.
        episode=item.get("episode_id")
        if episode:
            episodes=previous.get("structural_episode_ids",[])
            if not isinstance(episodes,list):raise ValueError("invalid_state")
            if episode in episodes or item["end_ms"]<previous.get("structural_end_ms",0):
                print("Duplicate or old structural WATCH suppressed")
                return
            message_id=send(token,chat,item["text"])
            previous.update(structural_episode_ids=(episodes+[episode])[-64:],
                            structural_end_ms=item["end_ms"],structural_message_id=message_id,
                            accepted_at_utc=now.isoformat())
            save(STATE,previous)
            print("Telegram API accepted structural WATCH; handset receipt unverified")
            return
        if previous.get("source")==item["source"] and previous.get("direction")==item["direction"]:
            print("Unchanged WATCH suppressed")
            return
        if item["end_ms"]<=previous.get("end_ms",0):
            print("Old observation suppressed")
            return
        message_id=send(token,chat,item["text"])
        previous.update(source=item["source"],direction=item["direction"],end_ms=item["end_ms"],
                        provider_message_id=message_id,accepted_at_utc=now.isoformat())
        save(STATE,previous)
        print("Telegram API accepted WATCH message; handset receipt unverified")
    except Exception as exc:
        # Never log exception strings: HTTP errors may contain credential URLs.
        print("Telegram adapter failed:",type(exc).__name__)
        raise SystemExit(1) from None

if __name__=="__main__":
    main()
