"""Research-only range episode recognizer; no changes to live trading or #24A.

A completed reclaim does not by itself delete a known Fibonacci range.
Track fresh excursions independently. A double-edge OHLC bar cannot prove
the chronological order of sweeps. Range retirement remains a separate,
unvalidated structural policy.
"""
def episodes(bounds, bars, step, at):
    lo, hi, since = bounds["low"], bounds["high"], bounds["confirmed_at"]
    if not lo < hi or since > at or step <= 0:
        raise ValueError("invalid range")
    seq = [b for b in bars if since <= b["t"] and b["t"] + step <= at]
    if [b["t"] for b in seq] != list(range(since, at // step * step, step)):
        return {"phase": "history_unverified", "current": None, "past": []}
    past, current = [], None
    for b in seq:
        below, above = b["l"] < lo, b["h"] > hi
        if below and above:
            return {"phase": "ambiguous_intrabar_order", "current": None,
                    "past": past + ([current] if current else []),
                    "ambiguous_open": b["t"]}
        if below or above:
            d = "long" if below else "short"
            v = b["l"] if below else b["h"]
            if current and d != current["direction"]:
                if current["reclaim_close"] is None:
                    return {"phase": "opposite_before_reclaim", "current": None,
                            "past": past + [current]}
                past.append(current)
                current = None
            # A same-side new sweep after a reclaim and an intervening
            # fully inside bar begins a new episode. Adjacent repeated
            # edge touches keep their original extreme.
            if current and current["reclaim_close"] is not None and current["inside_bar_after_reclaim"]:
                past.append(current)
                current = None
            if current is None:
                current = dict(direction=d, sweep_open=b["t"], extreme=v,
                               extreme_open=b["t"], reclaim_close=None,
                               inside_bar_after_reclaim=False)
            elif (v < current["extreme"] if d == "long" else v > current["extreme"]):
                current["extreme"], current["extreme_open"] = v, b["t"]
                current["reclaim_close"] = None
                current["inside_bar_after_reclaim"] = False
        if current:
            if lo <= b["c"] <= hi:
                if current["reclaim_close"] is None:
                    current["reclaim_close"] = b["t"] + step
                elif not below and not above:
                    current["inside_bar_after_reclaim"] = True
            else:
                current["reclaim_close"] = None
                current["inside_bar_after_reclaim"] = False
    phase = "inside_unswept" if current is None else (
        "reclaimed" if current["reclaim_close"] is not None else "excursion")
    return dict(phase=phase, current=current, past=past)


def route_geometry(bounds, episode, shift, entry, stop, target, at):
    """Conservative geometry; independently recognized H1 or M15 Shift.
    This does not validate the Shift itself, FTA, POI, execution or costs.
    The opposite edge is a reference, not a forced exact TP.
    """
    if not episode or shift.get("tf") not in ("1h", "15m"):
        return {"eligible": False, "reason": "shift_or_episode_missing"}
    d = episode["direction"]
    if not (shift["direction"] == d and episode["reclaim_close"] is not None
            and episode["reclaim_close"] <= at
            and shift["touch_at"] <= episode["extreme_open"] < shift["touch_at"] + (3600 if shift["tf"] == "1h" else 900)
            and episode["extreme"] == shift["extreme"]
            and shift["touch_at"] + (3600 if shift["tf"] == "1h" else 900) <= shift["shift_close"] <= at):
        return {"eligible": False, "reason": "chronology_or_anchor"}
    lo, hi = bounds["low"], bounds["high"]
    if not lo < entry < hi:
        return {"eligible": False, "reason": "entry_not_inside"}
    if not (stop <= episode["extreme"] < entry < target if d == "long"
            else target < entry < episode["extreme"] <= stop):
        return {"eligible": False, "reason": "risk_geometry"}
    return {"eligible": True, "target_boundary": hi if d == "long" else lo,
            "requires_independent_fta_and_rr": True, "shift_tf": shift["tf"]}


def preferred_confirmation(bounds, episode, shifts, entry, stop, target, at, range_tf):
    """For D1/H4 deviation, H1 alone is sufficient if independently confirmed.
    Prefer a known H1 over a known M15 for the same episode, not a future H1.
    This is evidence selection, not a rule to delay or duplicate executed entries.
    """
    if range_tf not in ("1d", "4h"):
        return None
    valid = []
    for q in shifts:
        evidence = route_geometry(bounds, episode, q, entry, stop, target, at)
        if evidence["eligible"]:
            valid.append((q, evidence))
    if not valid:
        return None
    q, evidence = min(valid, key=lambda pair: (pair[0]["tf"] != "1h",
                                                pair[0]["shift_close"]))
    return {"shift": q, "geometry": evidence}
