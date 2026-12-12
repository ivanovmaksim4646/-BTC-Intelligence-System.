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

def snapshot(preview, context, now):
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
    v = obj(value)
    if v.get("schema") != 1 or not isinstance(v.get("factors"),list):
        return "\nКонтекст: немає збереженого зрізу"
    groups = {k:[] for k in ("for","against","neutral","missing")}
    for f in v["factors"]:
        if isinstance(f,dict) and f.get("status") in groups and isinstance(f.get("name"),str) and isinstance(f.get("detail"),str):
            groups[f["status"]].append(f)
    def line(key, label, detail=True):
        rows=groups[key]
        return label+": "+("; ".join(x["name"]+(" "+x["detail"] if detail else "") for x in rows) if rows else "немає")
    basis = "графік + OF-фільтр" if v.get("basis") == "structure + OF gate" else "графічний сетап"
    def group_name(name):
        for prefix in ("Структура", "Spot Delta", "Futures Delta"):
            if name.startswith(prefix+" "):
                return prefix
        return name
    all_groups={group_name(f["name"]) for rows in groups.values() for f in rows}
    observed_groups={group_name(f["name"]) for key in ("for","against","neutral") for f in groups[key]}
    # A group is available if at least one of its observations is available.
    coverage=f"Групи даних: {len(observed_groups)}/{len(all_groups)} (часткова доступність можлива)"
    counts = f"Фактори: +{len(groups['for'])} / −{len(groups['against'])} / нейтр. {len(groups['neutral'])} / н/д {len(groups['missing'])}"
    return "\n"+ "\n".join([f"Основа: {basis}",coverage,counts,line("for","За"),line("against","Проти"),line("neutral","Контекст"),line("missing","Немає даних",False),"Контекст інформаційний; кількість ≠ ймовірність."]) 
