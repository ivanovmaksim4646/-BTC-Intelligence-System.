"""Research #24: positive range/deviation evidence, not blanket HTF veto.
No production changes, no outcome-driven thresholds, no new fill/stop model.
"""
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from src import okx_tda22_replay as prev
from src import okx_tda21_baseline_overlay as old
from src.okx_tda23_context_adapter import TDA

ROOT = Path("research/tda24-results")
base = old.base

def routes(evidence, plan):
    """Positive support from one confirmed range; unrelated frames are not vetoes.
    Keep the original risk geometry; stop must cover the deviation extreme.
    Aggressive route is a research hypothesis, not source-validated theory.
    """
    if evidence.get("shift_source") != "frozen_qm":
        return []
    found = []
    long = plan["direction"] == "long"
    for model in evidence["deviation_models"]:
        for name, items in (("conservative", [model["conservative"]]),
                            ("aggressive", model["aggressive"])):
            for e in items:
                if not e.get("eligible"):
                    continue
                anchor = e["structural_stop_anchor"]
                if not (plan["stop_loss"] <= anchor if long else plan["stop_loss"] >= anchor):
                    continue
                found.append(dict(tf=model["tf"], kind=model["kind"], route=name,
                                  stop_anchor=anchor, target_boundary=e["target_boundary"]))
    return found

def main():
    if sys.version_info[:3] != (3, 12, 16) or not __debug__:
        raise RuntimeError("Pinned Python 3.12.16 and assertions required")
    start, end = base.utc_date(base.START), base.utc_date(base.END)
    history, expected = prev.verified_history(start, end)
    idx = base.indexes(history)
    old.ROOT = base.ROOT = ROOT
    ROOT.mkdir(parents=True, exist_ok=True)
    with patch.object(base, "advance", old.advance):
        control = old.baseline_run(history, start, end, "365-day-tda24-control", True)
    old.compare_control(control, expected)
    assert control["journal"] == expected["journal"]
    print("TDA24_CONTROL_PARITY_OK", flush=True)
    base.write_result(control, history)
    old.rec.main()
    with (old.rec.ROOT / "events.jsonl").open() as lines:
        events, origins, _ = prev.filter_events(lines, history, idx)
    engine = TDA(history)
    original = old.tda.plans
    decisions = {}
    counts = Counter()

    def plans(frames, qs, close, mode, rejects):
        out = []
        for p in original(frames, qs, close, mode, rejects):
            q = p["shift_evidence"]
            z = p["origin_poi"]
            key = (close, p["direction"], q["shift_close"], q["touch_at"],
                   p["entry"], p["stop_loss"], p["take_profit"], z["tf"],
                   z["kind"], z["low"], z["high"], z["available_at"])
            if key not in decisions:
                evidence = engine.evaluate(p, close)
                support = routes(evidence, p)
                decisions[key] = dict(at=close, direction=p["direction"],
                    shift_close=q["shift_close"], entry=p["entry"],
                    stop=p["stop_loss"], target=p["take_profit"],
                    origin=z, shift_source=evidence["shift_source"], support=support)
                counts["supported" if support else "unsupported"] += 1
                for route in {s["route"] for s in support}:
                    counts[route] += 1
            support = decisions[key]["support"]
            if not support:
                rejects["no_positive_deviation_evidence"] += 1
                continue
            p["shift_evidence"] = {**q, "tda24_positive_routes": support}
            out.append(p)
        return out

    with patch.object(old.tda, "plans", plans):
        result = old.run_overlay(history, idx, events, start, end, "all")
    result["label"] = "365-day-tda24A"
    result["scope"] = "#13 first; supplemental retest with positive deviation evidence"
    base.write_result(result, history)
    def route_key(row):
        if row["admission_source"] == "baseline13":
            return "baseline13"
        return "+".join(sorted({x["route"] for x in row["shift_evidence"]["tda24_positive_routes"]}))
    (ROOT / "decisions.json").write_text(json.dumps(list(decisions.values()), indent=2, allow_nan=False))
    baseline = prev.closed_keys(control)
    retained = prev.closed_keys(result, "baseline13")
    summary = dict(control_13=old.tda.compact(control),
        variant_24A=old.tda.compact(result),
        by_admission_source=result["by_admission_source"],
        by_route=old.tda.groups(result["journal"], route_key),
        baseline_closed_overlap=len(baseline & retained),
        baseline_closed_missing=sorted(baseline-retained),
        history_hash_parity=True, full_control_journal_parity=True,
        context_counts=dict(counts), origin_counts=origins,
        limitations=["Same development sample, not independent validation.",
        "Uses existing #22A candidates and retest planner; no independent range trade generator.",
        "No blanket cross-frame veto; positive range evidence is an experimental admission rule.",
        "Aggressive geometry only, not a newly implemented outside-range entry/target model.",
        "Existing TP, RR, SL management and costs retained; one active slot can displace baseline trades.",
        "Monthly context, aggressive IFVG/RB origins, historical order flow and funding not validated."])
    (ROOT / "365-day-comparison.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
    print("TDA24_COMPARISON", json.dumps(summary, allow_nan=False), flush=True)

if __name__ == "__main__":
    main()
