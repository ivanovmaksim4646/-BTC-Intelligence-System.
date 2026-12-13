"""#23A: isolate Inside Bar context on the #22A candidate universe.
Frozen baseline, same costs, same annual history and one-slot policy.
No performance claims until replay completes; not an independent holdout.
"""
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from src import okx_tda22_replay as prev
from src import okx_tda21_baseline_overlay as old
from src.okx_tda23_inside_context import Context

ROOT = Path("research/tda23-results")
base = old.base


def main():
    if sys.version_info[:3] != (3, 12, 16) or not __debug__:
        raise RuntimeError("Pinned Python 3.12.16 and assertions required")
    start, end = base.utc_date(base.START), base.utc_date(base.END)
    history, expected = prev.verified_history(start, end)
    idx = base.indexes(history)
    old.ROOT = base.ROOT = ROOT
    ROOT.mkdir(parents=True, exist_ok=True)
    with patch.object(base, "advance", old.advance):
        control = old.baseline_run(history, start, end, "365-day-tda23-control", True)
    old.compare_control(control, expected)
    assert control["journal"] == expected["journal"]
    base.write_result(control, history)
    old.rec.main()
    with (old.rec.ROOT / "events.jsonl").open() as lines:
        events, origins, _ = prev.filter_events(lines, history, idx)
    context = Context(history["4h"], history["15m"])
    original_plans = old.tda.plans
    counts = Counter()
    seen = set()
    decisions = []

    def contextual_plans(frames, qs, close, mode, rejects):
        accepted = []
        for p in original_plans(frames, qs, close, mode, rejects):
            q = p["shift_evidence"]
            # Re-evaluate if the proposed entry or decision time changes.
            reasons, evidence = context.evaluate(q, close // 900 * 900, p["entry"])
            key = (q["direction"], q["shift_close"], q["touch_at"], p["entry"], tuple(reasons))
            if key not in seen:
                seen.add(key)
                counts["rejected" if reasons else "accepted"] += 1
                for reason in reasons:
                    counts[reason] += 1
                decisions.append(dict(direction=q["direction"], shift_close=q["shift_close"],
                                      touch_at=q["touch_at"], entry=p["entry"],
                                      reasons=reasons, context=evidence))
            if reasons:
                rejects.update(reasons)
                continue
            p["shift_evidence"] = {**q, "inside_bar_context": evidence}
            accepted.append(p)
        return accepted

    # Matched comparison on same freshly regenerated inputs, not archived outcomes.
    matched = old.run_overlay(history, idx, events, start, end, "all")
    matched["label"] = "365-day-tda23-matched-22A"
    base.write_result(matched, history)
    with patch.object(old.tda, "plans", contextual_plans):
        result = old.run_overlay(history, idx, events, start, end, "all")
    result["label"] = "365-day-tda23A"
    result["scope"] = "Frozen #13 plus #22A supplemental entries with causal mother-bar context"
    base.write_result(result, history)
    (ROOT / "context-decisions.json").write_text(json.dumps(decisions, indent=2, allow_nan=False))
    def compact(r):
        return {**old.tda.compact(r), "by_admission_source": r.get("by_admission_source"),
                "baseline_closed_overlap": len(prev.closed_keys(control) & prev.closed_keys(r, "baseline13"))
                if r is not control else len(prev.closed_keys(control))}
    summary = dict(control_13=compact(control), matched_22A=compact(matched), variant_23A=compact(result),
                   history_hash_parity=True, full_control_journal_parity=True,
                   origin_counts=origins, context_counts=dict(counts),
                   limitations=["Development sample only; no independent out-of-sample proof.",
                                "D1/W1 and H4 Inside Bar only, not general impulse/correction ranges.",
                                "No aggressive outside-range entry or new independent Inside Bar trade generation.",
                                "No historical order flow, funding or liquidation data; frozen #13 costs.",
                                "Both swept retires a mother-bar thesis; nested mother and equal-edge policies are engineering choices.",
                                "Any unresolved contextual opposition is a candidate veto in this experiment, not a proven course rule."])
    (ROOT / "365-day-comparison.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
    print("TDA23_COMPARISON", json.dumps(summary, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
