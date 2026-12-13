"""Research #22. Validate the incoming leg of a previously confirmed M15 Shift."""
from bisect import bisect_right

STEP = 900


def at_leg_extreme(direction, values):
    """Values start AFTER the pivot and end at the proposed touch, inclusive.

    An equal retest is allowed. The order of wick extremes inside the pivot
    candle is unknown. A new opposite swing starts a new local leg.
    """
    if not values or direction not in ("long", "short"):
        raise ValueError("invalid reaction leg")
    return values[-1] == (min(values) if direction == "long" else max(values))


def reaction_status(event, bars, opens):
    """Apply only to active H1/H4 working POIs, after #20 Shift validation."""
    zone = event["working_poi"]
    if zone["tf"] == "KEY":
        return "key_unchanged"
    if zone["tf"] not in ("1h", "4h") or zone["state"] != "active":
        raise ValueError("unexpected origin")
    pivot, touch = event["swing_at"], event["touch_at"]
    if not (zone["available_at"] <= touch and pivot < touch < event["shift_close"] - STEP):
        raise ValueError("invalid event chronology")
    leg = bars[bisect_right(opens, pivot):bisect_right(opens, touch)]
    if not leg or [b["t"] for b in leg] != list(range(pivot + STEP, touch + STEP, STEP)):
        raise ValueError("missing M15 leg")
    field = "l" if event["direction"] == "long" else "h"
    values = [b[field] for b in leg]
    if values[-1] != event["extreme"] or not (
        leg[-1]["l"] <= zone["high"] and leg[-1]["h"] >= zone["low"]
    ):
        raise ValueError("touch does not match recorded candle/POI")
    if at_leg_extreme(event["direction"], values):
        return "leg_extreme"
    return "earlier_deeper_extreme"
