"""#25: test synchronized working POIs, keeping #13 priority and #22 Shift."""
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from src import okx_tda22_replay as prev
from src import okx_tda21_baseline_overlay as old


ROOT = Path("research/tda25-holdout")
base = old.base

from src.okx_tda25_replay import routes

def main():
    if sys.version_info[:3] != (3, 12, 16) or not __debug__:
        raise RuntimeError("Pinned Python 3.12.16 and assertions required")
    base.START, base.END = "2024-10-01", "2025-10-01"
    start, end = base.utc_date(base.START), base.utc_date(base.END)
    assert end-start == 365*86400
    history = {tf: base.download(tf, start, end) for tf in base.FRAMES}
    manifest = {tf: {"sha256": old.replay.digest(bars)} for tf, bars in history.items()}
    manifest_path = ROOT / "input.json"
    idx = base.indexes(history)
    old.ROOT = base.ROOT = ROOT
    ROOT.mkdir(parents=True, exist_ok=True)
    with patch.object(base, "advance", old.advance):
        control = old.baseline_run(history, start, end, "365-day-tda25-control", True)
    manifest_path.write_text(json.dumps({"history": manifest}))
    old.rec.CONTROL = manifest_path
    base.write_result(control, history)
    old.rec.main()
    with (old.rec.ROOT / "events.jsonl").open() as lines:
        events, origins, _ = prev.filter_events(lines, history, idx)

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
                support = routes(p)
                decisions[key] = dict(at=close, direction=p["direction"],
                    shift_close=q["shift_close"], entry=p["entry"],
                    stop=p["stop_loss"], target=p["take_profit"],
                    origin=z, shift_source="TDA22", support=support)
                counts["supported" if support else "unsupported"] += 1
                for route in support:
                    counts[route] += 1
            support = decisions[key]["support"]
            if not support:
                rejects["no_synchronized_context"] += 1
                continue
            p["shift_evidence"] = {**q, "tda25_positive_routes": support}
            out.append(p)
        return out

    with patch.object(old.tda, "plans", plans):
        result = old.run_overlay(history, idx, events, start, end, "all")
    result["label"] = "365-day-tda25A"
    result["scope"] = "#13 first; supplemental retest with synchronized POI evidence"
    base.write_result(result, history)
    def route_key(row):
        if row["admission_source"] == "baseline13":
            return "baseline13"
        return "+".join(sorted(row["shift_evidence"]["tda25_positive_routes"]))
    (ROOT / "decisions.json").write_text(json.dumps(list(decisions.values()), indent=2, allow_nan=False))
    baseline = prev.closed_keys(control)
    retained = prev.closed_keys(result, "baseline13")
    summary = dict(control_13=old.tda.compact(control),
        variant_25A=old.tda.compact(result),
        by_admission_source=result["by_admission_source"],
        by_route=old.tda.groups(result["journal"], route_key),
        baseline_closed_overlap=len(baseline & retained),
        baseline_closed_missing=sorted(baseline-retained),
        history_hash_parity=True, paired_history=manifest, period=[base.START,base.END],
        context_counts=dict(counts), origin_counts=origins,
        limitations=["Earlier separate year; historical holdout only, no live promotion.",
                     "Same M15 extreme in active H4 and H1 zones OR active POI plus fresh key sweep.",
                     "Experimental context only. Frozen #13 manager, one slot; no historical funding."])
    assert control["history"] == result["history"]
    metrics = ("pnl_pct", "win_rate_pct")
    summary["beats_control"] = (
        len(prev.closed_keys(result)) > len(baseline)
        and all(result["stats"][k] > control["stats"][k] for k in metrics)
        and (result["profit_factor_usd"] or 0) > control["profit_factor_usd"]
        and result["closed_equity_drawdown_pct"] <= control["closed_equity_drawdown_pct"])
    (ROOT / "365-day-comparison.json").write_text(json.dumps(summary, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
