"""Paired #22A/B replay. Only the supplemental incoming M15 leg changes."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

from src import okx_tda21_baseline_overlay as old
from src.okx_tda22_reaction import reaction_status
from src.okx_tda22_verify import CLOSED, PRIOR, verify_exact

ROOT = Path("research/tda22-results")
base = old.base


def save(name, value):
    ROOT.mkdir(exist_ok=True, parents=True)
    (ROOT / name).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def verified_history(start, end):
    original = json.loads(old.CONTROL.read_text())
    assert end - start == 365 * 86400
    history = {}
    for tf in base.FRAMES:
        bars = base.download(tf, start, end)
        assert old.replay.digest(bars) == original["history"][tf]["sha256"], tf
        history[tf] = bars
    return history, original


def filter_events(lines, history, idx):
    events = defaultdict(list)
    seen = set()
    counts = Counter()
    rejected = []
    for line in lines:
        for q in old.tda.convert(json.loads(line)):
            if not old.qualified(q, "all"):
                continue
            z = q["working_poi"]
            key = (q["direction"], q["shift_close"], q["touch_at"], z["tf"],
                   z["kind"], z["low"], z["high"], z["available_at"])
            if key in seen:
                continue
            seen.add(key)
            status = reaction_status(q, history["15m"], idx["15m"])
            counts[status] += 1
            if status == "earlier_deeper_extreme":
                rejected.append(dict(direction=q["direction"], shift_close=q["shift_close"],
                                     swing_at=q["swing_at"], touch_at=q["touch_at"],
                                     extreme=q["extreme"], origin=z, reason=status))
                continue
            # Preserve the original ordering, ranking and evidence of each candidate.
            events[q["shift_close"]].append(q)
    if not events:
        raise ValueError("no events for replay")
    return events, dict(counts), rejected


def closed_keys(result, source=None):
    return {old.key(r) for r in result["journal"] if r["status"] in CLOSED
            and (source is None or r["admission_source"] == source)}


def smoke(history, idx):
    # Check plumbing on one day around the first audited POI. Only archived
    # decisions are supplied, so this is not a performance estimate.
    archive = json.loads((PRIOR / "365-day-tda21-all.json").read_text())
    inputs = [r["shift_evidence"] for r in archive["journal"]
              if r["admission_source"] == "supplemental20" and r["status"] in CLOSED]
    start = inputs[0]["shift_close"] - 300
    lines = (json.dumps(q) for q in inputs if start < q["shift_close"] <= start + 86400)
    events, counts, _ = filter_events(lines, history, idx)
    report = old.run_overlay(history, idx, events, start, start + 86400, "all")
    assert report["evaluated_m5"] + report["skipped_active_m5"] == 288
    assert report["opportunities"].get("supplemental_evaluations", 0) > 0
    save("smoke.json", {"start": start, "bars_m5": 288, "candidate_origins": counts,
                        "opportunities": report["opportunities"], "scope": "integration only"})


def run(history, idx, expected, start, end):
    old.ROOT = base.ROOT = ROOT
    with patch.object(base, "advance", old.advance):
        control = old.baseline_run(history, start, end, "365-day-tda22-control", True)
    old.compare_control(control, expected)
    assert control["journal"] == expected["journal"], "full #13 journal changed"
    base.write_result(control, history)
    print("TDA22_CONTROL_PARITY_OK", flush=True)

    # Generate the same #21 candidate universe on the pinned interpreter.
    # Reuse the hash-checked on-disk history, including warmup.
    old.rec.main()
    with (old.rec.ROOT / "events.jsonl").open() as lines:
        events, counts, rejected = filter_events(lines, history, idx)
    save("rejected-anchors.json", rejected)
    prior = json.loads((PRIOR / "365-day-comparison.json").read_text())
    summary = {
        "python": sys.version, "history": control["history"],
        "start": base.START, "end_exclusive": base.END,
        "control_13": old.tda.compact(control), "full_journal_parity": True,
        "audit_verified": True, "candidate_origin_counts": counts, "variants": {},
        "limits": [
            "Same development sample. No independent out-of-sample claim.",
            "One slot: supplemental admissions can displace later baseline orders.",
            "A rejected anchor need not remove a trade: another valid anchor can survive.",
            "Frozen #13 fixed costs. Historical funding, order flow and liquidation data absent.",
            "Leg consistency is not a discretionary validity label."
        ],
    }
    for variant, policy in (("22A", "all"), ("22B", "corroborated")):
        result = old.run_overlay(history, idx, events, start, end, policy)
        result["label"] = "365-day-tda" + variant
        result["scope"] = "#22 incoming M15 leg check; " + result["scope"]
        kept = closed_keys(result, "baseline13")
        baseline = closed_keys(control)
        result["baseline_closed_shift_overlap"] = len(baseline & kept)
        result["baseline_orders_displaced_or_changed"] = len(baseline - kept)
        base.write_result(result, history)
        previous = prior["variants"][policy]
        summary["variants"][variant] = {
            **old.tda.compact(result), "policy": policy,
            "by_admission_source": result["by_admission_source"],
            "opportunities": result["opportunities"],
            "closed": sum(r["status"] in CLOSED for r in result["journal"]),
            "baseline_closed_shifts_missing": sorted(baseline - kept),
            "pnl_change_pp_vs_13": result["stats"]["pnl_pct"] - control["stats"]["pnl_pct"],
            "pnl_change_pp_vs_matched_21": result["stats"]["pnl_pct"] - previous["stats"]["pnl_pct"],
        }
        save("365-day-comparison.json", summary)
        print(variant, result["stats"], flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 12, 16) or not __debug__:
        raise RuntimeError("Python 3.12.16 with assertions required")
    start, end = base.utc_date(base.START), base.utc_date(base.END)
    history, expected = verified_history(start, end)
    idx = base.indexes(history)
    if args.verify_only:
        evidence = verify_exact(history, idx)
        smoke(history, idx)
        save("exact-audit.json", evidence)
        print("TDA22_OHLC_OK", Counter(r["decision"] for r in evidence), flush=True)
        return
    if not (ROOT / "exact-audit.json").exists():
        raise RuntimeError("Run --verify-only first")
    assert json.loads((ROOT / "exact-audit.json").read_text()) == verify_exact(history, idx)
    run(history, idx, expected, start, end)


if __name__ == "__main__":
    main()
