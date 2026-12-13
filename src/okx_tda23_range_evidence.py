"""Research-only TDA range evidence. No admission, execution or Shift changes.

Stored course contract: last impulse extreme -> first opposite swing,
midpoint reaction confirms, boundaries frozen. Do not expire on first
outside close. Pivot/reaction details are engineering proxies.
"""
from src.okx_entry_evidence_gate_v1 import confirmed_pivots

def closed(bars, step, at):
    return [b for b in bars if b["t"] + step <= at]

def structure(bars, step, at):
    seq = closed(bars, step, at)
    highs = confirmed_pivots(seq, step, "long", at)
    lows = confirmed_pivots(seq, step, "short", at)
    if len(highs) < 2 or len(lows) < 2:
        return {"phase": "unknown", "highs": highs[-2:], "lows": lows[-2:]}
    dh = highs[-1]["level"] - highs[-2]["level"]
    dl = lows[-1]["level"] - lows[-2]["level"]
    phase = "long" if dh > 0 and dl > 0 else "short" if dh < 0 and dl < 0 else "mixed"
    # Mixed swing sequence does not, by itself, prove a confirmed range.
    return {"phase": phase, "highs": highs[-2:], "lows": lows[-2:]}

def fib_range(bars, step, at):
    seq = closed(bars, step, at)
    highs = confirmed_pivots(seq, step, "long", at)
    lows = confirmed_pivots(seq, step, "short", at)
    candidates = []
    for down, ends, opposite in ((True, lows, highs), (False, highs, lows)):
        for p in ends:
            before = [x for x in opposite if x["pivot_at"] < p["pivot_at"]]
            after = [x for x in opposite if x["pivot_at"] > p["pivot_at"]]
            if not before or not after:
                continue
            origin, q = before[-1], after[0]
            prev = [x for x in ends if x["pivot_at"] < origin["pivot_at"]]
            if not prev:
                continue
            ref = prev[-1]
            if not any(origin["pivot_at"] < b["t"] <= p["pivot_at"]
                       and ref["confirmed_at"] <= b["t"]
                       and (b["c"] < ref["level"] if down else b["c"] > ref["level"])
                       for b in seq):
                continue
            lo, hi = sorted((p["level"], q["level"]))
            if not lo < hi or (down and p["level"] >= q["level"]) or (not down and p["level"] <= q["level"]):
                continue
            mid = (lo + hi) / 2
            # First opposite swing remains fixed; don't move it to later pivots.
            if any(b["l"] < lo or b["h"] > hi for b in seq
                   if p["pivot_at"] < b["t"] <= q["pivot_at"]):
                continue
            for b in seq:
                if b["t"] <= q["pivot_at"]:
                    continue
                if b["l"] < lo or b["h"] > hi:
                    break
                reaction = b["l"] <= mid < b["c"] if down else b["h"] >= mid > b["c"]
                if not reaction:
                    continue
                confirmed = max(p["confirmed_at"], q["confirmed_at"], b["t"] + step)
                if confirmed > at:
                    break
                if any(x["l"] < lo or x["h"] > hi for x in seq
                       if b["t"] < x["t"] < confirmed):
                    break
                candidates.append(dict(low=lo, high=hi, mid=mid, confirmed_at=confirmed,
                    impulse_end=p["pivot_at"], first_opposite=q["pivot_at"],
                    reaction_open=b["t"], impulse_direction="short" if down else "long"))
                break
    # Prefer the last confirmed impulse endpoint, not a delayed midpoint reaction
    # on an older impulse. Lifecycle is evaluated independently below.
    return max(candidates, key=lambda x: (x["impulse_end"], x["confirmed_at"])) if candidates else None

def range_state(bounds, bars, step, at):
    """Report one-sided excursion / reclaim, not an automatic trade.
    Both edges swept retires this particular thesis (experimental convention).
    Require continuous coverage from confirmation. A close outside is not a veto.
    """
    lo, hi, since = bounds["low"], bounds["high"], bounds["confirmed_at"]
    if not lo < hi or since > at:
        raise ValueError("invalid or not-yet-confirmed range")
    seq = [b for b in closed(bars, step, at) if b["t"] >= since]
    if [b["t"] for b in seq] != list(range(since, at // step * step, step)):
        return {"phase": "history_unverified"}
    side = None
    extreme = None
    extreme_at = None
    first = None
    reclaim = None
    for b in seq:
        below, above = b["l"] < lo, b["h"] > hi
        if below and above or (side == "long" and above) or (side == "short" and below):
            return {"phase": "both_edges_swept", "resolved_at": b["t"] + step}
        if below or above:
            d = "long" if below else "short"
            v = b["l"] if below else b["h"]
            if side is None:
                side, first = d, b["t"]
            if extreme is None or (v < extreme if d == "long" else v > extreme):
                extreme, extreme_at = v, b["t"]
                reclaim = None
        if side:
            if lo <= b["c"] <= hi:
                if reclaim is None:
                    reclaim = b["t"] + step
            else:
                reclaim = None
    if side is None:
        return {"phase": "inside_unswept"}
    return dict(phase="reclaimed" if reclaim is not None else "excursion",
                direction=side, sweep_open=first, extreme=extreme,
                extreme_open=extreme_at, reclaim_close=reclaim)

def deviation_evidence(bounds, phase, shift, entry, at):
    """Use existing Shift evidence, never create a new Shift.
    Conservative eligibility only. Outside/aggressive cases are recorded
    separately, not enabled without explicit POI and entry validation.
    """
    if phase.get("phase") not in ("excursion", "reclaimed"):
        return {"eligible": False, "reason": "no_single_edge_deviation"}
    if shift["direction"] != phase["direction"] or not (
        phase["extreme_open"] <= shift["shift_close"] - 900
        and phase["extreme_open"] <= shift["touch_at"] < shift["shift_close"] <= at
    ):
        return {"eligible": False, "reason": "shift_not_after_deviation"}
    if phase["phase"] != "reclaimed" or not bounds["low"] < entry < bounds["high"]:
        return {"eligible": False, "reason": "outside_route_unvalidated"}
    if phase["reclaim_close"] > at:
        return {"eligible": False, "reason": "reclaim_not_known"}
    if shift["extreme"] != phase["extreme"]:
        return {"eligible": False, "reason": "shift_not_anchored_to_deviation_extreme"}
    return {"eligible": True, "reason": "conservative_geometry_only",
            "structural_stop_anchor": phase["extreme"],
            "target_boundary": bounds["high"] if shift["direction"] == "long" else bounds["low"]}
