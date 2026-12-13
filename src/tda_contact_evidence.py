"""Research-only causal M15 POI contact evidence; no trade admission."""
STEP = 900

def contact_episodes(bars, zone, decision_at):
    """Group consecutive overlapping closed bars; retain approach and extremes.
    A separate contact episode is evidence, not automatically a valid retest.
    Missing bars or history are explicit; no intrabar ordering is inferred.
    """
    direction = zone["direction"]
    if direction not in ("long", "short") or zone["low"] > zone["high"]:
        raise ValueError("invalid zone")
    low, high = zone["low"], zone["high"]
    available = zone["available_at"]
    known = [b for b in bars if b["t"] + STEP <= decision_at]
    if any(b["t"] >= c["t"] for b,c in zip(known,known[1:])):
        raise ValueError("unordered candles")
    episodes = []
    prev = None
    active = None
    for b in known:
        t = b["t"]
        if t < available:
            prev = b
            continue
        contiguous = prev is not None and prev["t"] + STEP == t
        overlaps = b["l"] <= high and b["h"] >= low
        if not contiguous:
            active = None
        if not overlaps:
            active = None
        else:
            extreme = b["l"] if direction == "long" else b["h"]
            if active is None:
                approach = "unknown"
                if contiguous and prev["t"] >= available:
                    if prev["l"] > high: approach = "above"
                    elif prev["h"] < low: approach = "below"
                    else: approach = "already_overlapping"
                active = {"first_touch":t,"last_touch":t,"extreme":extreme,
                          "extreme_times":[t],"approach":approach,
                          "history_gap":not contiguous,"contacts":0}
                episodes.append(active)
            active["contacts"] += 1
            active["last_touch"] = t
            old = active["extreme"]
            if (extreme < old if direction == "long" else extreme > old):
                active["extreme"] = extreme
                active["extreme_times"] = [t]
            elif extreme == old and t not in active["extreme_times"]:
                active["extreme_times"].append(t)
        prev = b
    return episodes

def shift_evidence(bars, direction, swing_at, swing_level, confirmed_at, extreme_at, decision_at):
    """Check supplied anchor chronology and first closed break; not a swing selector."""
    if direction not in ("long","short"):
        raise ValueError("invalid direction")
    if not swing_at < extreme_at or confirmed_at > decision_at:
        return {"status":"invalid_chronology"}
    known = [b for b in bars if swing_at < b["t"] and b["t"]+STEP <= decision_at]
    if [b["t"] for b in known] != list(range(swing_at+STEP,decision_at,STEP)):
        return {"status":"missing_history"}
    crosses = [b for b in known if (b["c"] > swing_level if direction=="long" else b["c"] < swing_level)]
    if not crosses:
        return {"status":"no_body_break"}
    first = crosses[0]["t"]+STEP
    if first <= extreme_at+STEP or first < confirmed_at:
        return {"status":"break_precedes_reaction_or_confirmation","first_close":first}
    if first != decision_at:
        return {"status":"not_first_break","first_close":first}
    return {"status":"first_body_break","first_close":first}
