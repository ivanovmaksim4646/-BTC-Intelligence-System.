"""#23 first isolated course-derived experiment: causal Inside Bar context.

Only supplemental admissions are filtered. No change to Shift, #13,
production signals or execution. UTC D1/W1 derived from complete H4 bars.
A same-direction sweep is not a standalone signal. No absorption inference.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

STEP = 900
DAY = 86400
WEEK = 7 * DAY
MONDAY_OFFSET = 4 * DAY


def aggregate(h4, step, offset=0):
    groups = {}
    for b in h4:
        t = ((b["t"] - offset) // step) * step + offset
        groups.setdefault(t, []).append(b)
    out = []
    for t, seq in sorted(groups.items()):
        if [b["t"] for b in seq] != list(range(t, t + step, 14400)):
            continue
        out.append(dict(t=t, o=seq[0]["o"], h=max(b["h"] for b in seq),
                        l=min(b["l"] for b in seq), c=seq[-1]["c"]))
    return out


@dataclass(frozen=True)
class Mother:
    low: float
    high: float
    formed: int
    mother_open: int


def patterns(bars, step):
    """Keep the original mother during consecutive nested inside candles."""
    out = []
    active = None
    for a, b in zip(bars, bars[1:]):
        if b["t"] != a["t"] + step:
            active = None
            continue
        if active and active.low <= b["l"] <= b["h"] <= active.high:
            continue
        active = None
        if a["l"] <= b["l"] <= b["h"] <= a["h"] and (a["l"] < b["l"] or b["h"] < a["h"]):
            active = Mother(a["l"], a["h"], b["t"] + step, a["t"])
            out.append(active)
    return out


def state(mother, bars):
    """Use only closed subordinate candles. Both edges swept ends this thesis.
    OHLC cannot order two sweeps in one candle. No fabricated intrabar ordering.
    """
    sides = set()
    first = None
    for b in bars:
        low = b["l"] < mother.low
        high = b["h"] > mother.high
        if low or high:
            if first is None:
                first = b["t"]
            if low:
                sides.add("long")
            if high:
                sides.add("short")
        if len(sides) == 2:
            return "resolved_both_edges", None, first
    if not sides:
        return "unswept", None, None
    direction = next(iter(sides))
    if mother.low <= bars[-1]["c"] <= mother.high:
        return "reclaimed", direction, first
    return "outside", direction, first


class Context:
    def __init__(self, h4, m15):
        self.m15 = m15
        self.opens = [b["t"] for b in m15]
        self.by_tf = {}
        for tf, bars, step in (("1w", aggregate(h4, WEEK, MONDAY_OFFSET), WEEK),
                               ("1d", aggregate(h4, DAY), DAY),
                               ("4h", h4, 14400)):
            ps = patterns(bars, step)
            self.by_tf[tf] = ([p.formed for p in ps], ps)

    def evaluate(self, q, close, entry):
        """Only the mother known before the originating touch may constrain it.
        Missing history is reported, never silently treated as a sweep.
        Conservative route only; an outside aggressive route is not enabled here.
        """
        evidence = {}
        touch = q["touch_at"]
        if touch >= close:
            raise ValueError("touch must precede decision")
        for tf, (times, ps) in self.by_tf.items():
            i = bisect_right(times, touch) - 1
            if i < 0:
                evidence[tf] = {"state": "not_observed"}
                continue
            p = ps[i]
            lo = bisect_left(self.opens, p.formed)
            hi = bisect_right(self.opens, close - STEP)
            if lo >= hi or self.opens[lo] != p.formed or self.opens[hi-1] + STEP != close:
                evidence[tf] = {"state": "history_unverified"}
                continue
            seq = self.m15[lo:hi]
            if len(seq) * STEP != close - p.formed:
                evidence[tf] = {"state": "history_unverified"}
                continue
            status, direction, first = state(p, seq)
            evidence[tf] = dict(state=status, direction=direction, sweep_at=first,
                                mother_low=p.low, mother_high=p.high, formed=p.formed)
        reasons = []
        for tf, e in evidence.items():
            status = e["state"]
            if status == "unswept" and e["mother_low"] <= entry <= e["mother_high"]:
                reasons.append(tf + "_inside_mother_before_sweep")
            elif status in ("reclaimed", "outside"):
                if e["direction"] != q["direction"]:
                    reasons.append(tf + "_opposite_sweep_context")
                elif e["sweep_at"] > touch:
                    reasons.append(tf + "_touch_before_sweep")
                elif status == "outside" or not e["mother_low"] <= entry <= e["mother_high"]:
                    reasons.append(tf + "_conservative_reclaim_or_entry_missing")
        return reasons, evidence
