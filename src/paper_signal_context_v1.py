"""Informational snapshot for admitted PAPER signals; never a trading gate."""
import datetime as dt
import math
from src.okx_confluence_v2 import VENUE, fresh

TFS = ("5m", "15m", "1h", "4h")
LABELS = {"5m":"M5","15m":"M15","1h":"H1","4h":"H4"}

def obj(value):
    return value if isinstance(value, dict) else {}

def number(value):
    try:
        if isinstance(value, bool):
            return None
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError, OverflowError):
        return None

def snapshot(preview, context, now, binance=None):
    p = obj(preview.get("paper_signal"))
    direction = p.get("direction")
    result = {"schema":1, "asof_utc":preview.get("generated_at_utc"),
              "basis":"structure + OF gate" if p.get("entry_mode") is None else "structure only",
              "factors":[]}
    factors = result["factors"]
    def add(name, status, detail):
        factors.append({"name":name,"status":status,"detail":detail})
    valid = (context.get("source") == VENUE and
             context.get("classification") == "okx_confluence_research_only" and
             fresh(context.get("generated_at_utc"), now, 120) and
             context.get("m5_close_s") == p.get("entry_close_utc"))
    if valid:
        try:
            source_time = dt.datetime.fromisoformat(context["generated_at_utc"].replace("Z","+00:00"))
            signal_time = dt.datetime.fromisoformat(preview["generated_at_utc"].replace("Z","+00:00"))
            valid = 0 <= (signal_time-source_time).total_seconds() <= 120
        except (KeyError, ValueError, TypeError, AttributeError):
            valid = False
    if not valid:
        context = {}
    result["context_asof_utc"] = context.get("generated_at_utc")
    for tf in TFS:
        s = obj(context.get("structure")).get(tf)
        if s in ("bullish","bearish"):
            actual = "long" if s == "bullish" else "short"
            add("Структура "+LABELS[tf], "for" if actual == direction else "against", actual.upper())
        else:
            add("Структура "+LABELS[tf], "neutral" if s == "mixed" else "missing", "змішана" if s == "mixed" else "немає підтвердження")
    for venue, name in (("spot","Spot Delta"),("futures","Futures Delta")):
        for tf in TFS:
            w = obj(obj(obj(context.get("flow")).get(tf)).get(venue))
            n = number(w.get("delta_btc"))
            if n is None or w.get("quality") != "volume_reconciled_not_sequence_certified":
                add(name+" "+LABELS[tf], "missing", "немає звіреного обсягу")
            else:
                status = "neutral" if n == 0 else "for" if (n > 0) == (direction == "long") else "against"
                add(name+" "+LABELS[tf], status, f"{n:+.2f} BTC")
    deriv = obj(context.get("derivatives"))
    oi = obj(deriv.get("oi_change"))
    n = number(oi.get("delta_btc"))
    add("OI", "neutral" if n is not None else "missing", f"{n:+.2f} BTC (два знімки; напрям не доведено)" if n is not None else "недоступно")
    n = number(obj(deriv.get("funding")).get("rate_percent"))
    add("Funding", "neutral" if n is not None else "missing", f"{n:+.5f}% (ставка, не напрям)" if n is not None else "недоступно")
    n = number(obj(deriv.get("mark_index")).get("premium_bps"))
    add("Mark/index", "neutral" if n is not None else "missing", f"{n:+.2f} bps (миттєва премія)" if n is not None else "недоступно")
    side = obj(context.get("liquidity")).get("resting_side")
    sides = {"balanced":"баланс","bid_heavier":"більше bids","ask_heavier":"більше asks"}
    add("Order Book", "neutral" if side in sides else "missing", sides.get(side,"недоступно")+"; заявки можуть бути скасовані")
    if binance is not None:
        from src.binance_futures_depth_v1 import fresh_sample
        try:
            stamp=dt.datetime.fromisoformat(preview["generated_at_utc"].replace("Z","+00:00"))
            book=fresh_sample(binance,int(stamp.timestamp()*1000)) if stamp.tzinfo else None
        except (KeyError,ValueError,TypeError,AttributeError):
            book=None
        if book:
            w=book.get("window_summary")
            if w:
                detail=f"top20 медіана BID {w['median_bid_btc']:.2f} / ASK {w['median_ask_btc']:.2f} BTC ({w['span_ms']/1000:.1f} с)"
            else:
                detail=f"top20 BID {book['top20_bid_btc']:.2f} / ASK {book['top20_ask_btc']:.2f} BTC"
            add("Binance Futures Book","neutral",detail+"; заявки можуть бути скасовані")
            result["binance_futures_book"]=book
        else:
            add("Binance Futures Book","missing","немає свіжого зрізу до сигналу")
    n = number(obj(context.get("breadth")).get("btc_d_pct"))
    add("BTC.D / TOTAL", "neutral" if n is not None else "missing", f"BTC.D {n:.2f}% (CoinGecko, без оцінки тренду)" if n is not None else "немає свіжих проксі")
    add("Макро", "missing", "немає підтвердженої оцінки новин/консенсусу")
    add("ETF", "missing", "немає перевірених потоків ETF")
    add("Карта ліквідацій", "missing", "немає перевіреної карти")
    add("CVD", "missing", "без сертифікованої безперервної послідовності; Delta показано окремо")
    add("Сесія", "neutral", "сесійна модель" if p.get("model") == "SESSION_SWEEP_M15_SHIFT" else "не є умовою цієї моделі")
    result["conflicts"] = [x for x in context.get("conflicts",[]) if isinstance(x,str)] if isinstance(context.get("conflicts"),list) else []
    return result

def format_snapshot(value):
    """Compact notification only. Full precision and reasons remain in journal."""
    v = obj(value)
    if v.get("schema") != 1 or not isinstance(v.get("factors"),list):
        return "\n\nКонтекст: немає збереженого зрізу"
    by_name={}
    for f in v["factors"]:
        if isinstance(f,dict) and f.get("status") in ("for","against","neutral","missing") and isinstance(f.get("name"),str) and isinstance(f.get("detail"),str):
            by_name[f["name"]]=f
    def group_name(name):
        for prefix in ("Структура","Spot Delta","Futures Delta"):
            if name.startswith(prefix+" "):return prefix
        return name
    groups={group_name(n) for n in by_name}
    available={group_name(n) for n,f in by_name.items() if f["status"]!="missing"}
    def group_labels(status):
        parts=[]
        for prefix,label in (("Структура","Структура"),("Spot Delta","Spot Δ"),("Futures Delta","Futures Δ")):
            tfs=[LABELS[tf] for tf in TFS if obj(by_name.get(prefix+" "+LABELS[tf])).get("status")==status]
            if tfs:parts.append(label+" "+"/".join(tfs))
        parts.extend(n for n,f in by_name.items() if group_name(n)==n and f["status"]==status)
        return "; ".join(parts)
    def delta_line(prefix,label):
        values=[]
        for tf in TFS:
            f=obj(by_name.get(prefix+" "+LABELS[tf]))
            n=number(f.get("detail","").removesuffix(" BTC")) if f.get("status") in ("for","against","neutral") else None
            values.append("н/д" if n is None else f"{n:+.1f}")
        return label+": "+" / ".join(values)+" BTC"
    basis="графік + OF-фільтр" if v.get("basis")=="structure + OF gate" else "графічний сетап"
    lines=[f"Основа: {basis} · дані {len(available)}/{len(groups)}",
           "", "✅ За: "+(group_labels("for") or "не виявлено"),
           "⚠️ Проти: "+(group_labels("against") or "не виявлено серед доступних даних"),
           "", "Δ M5 / M15 / H1 / H4",
           delta_line("Spot Delta","Spot"),delta_line("Futures Delta","Futures")]
    mixed=[LABELS[tf] for tf in TFS if obj(by_name.get("Структура "+LABELS[tf])).get("status")=="neutral"]
    neutral=[]
    if mixed:neutral.append("Структура "+"/".join(mixed)+" змішана")
    for name in ("OI","Funding","Mark/index","Order Book","Binance Futures Book","BTC.D / TOTAL"):
        f=obj(by_name.get(name))
        if f.get("status")=="neutral":
            detail=f["detail"].split(" (",1)[0].split(";",1)[0]
            if name=="OI":detail+=" (напрям невідомий)"
            neutral.append(("" if name=="BTC.D / TOTAL" else name+" ")+detail)
    if neutral:lines.extend(["","ℹ️ Контекст: "+"; ".join(neutral)])
    missing=[]
    for group in dict.fromkeys(group_name(n) for n in by_name):
        absent=[n for n,f in by_name.items() if group_name(n)==group and f["status"]=="missing"]
        if not absent:continue
        if group not in available:missing.append(group)
        else:missing.append(group+" "+"/".join(n.removeprefix(group+" ") for n in absent))
    if missing:lines.extend(["","Н/Д: "+", ".join(missing)])
    lines.extend(["","Контекст інформаційний, не ймовірність."])
    return "\n\n"+"\n".join(lines)
