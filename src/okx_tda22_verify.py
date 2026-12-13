"""#22 audit checks. Outcomes only enter the descriptive breakdown after classification."""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from src import okx_tda20_recognition as detector
from src import okx_tda21_baseline_overlay as old
from src.okx_tda22_reaction import at_leg_extreme, reaction_status

FIXTURE = Path("research/tda22-validation/chart-check.json")
AUDIT = Path("research/tda21-entry-audit/evidence.json")
PRIOR = Path("research/tda21-results")
CLOSED = {"win", "loss", "be"}


def audit_rows():
    control = json.loads(old.CONTROL.read_text())
    reproduced = json.loads((PRIOR / "365-day-tda21-control.json").read_text())
    overlay = json.loads((PRIOR / "365-day-tda21-all.json").read_text())
    for key in ("journal", "stats", "history"):
        assert control[key] == reproduced[key], key
    assert control["history"] == overlay["history"]
    rows = json.loads(AUDIT.read_text())
    controls = [r for r in rows if r["source"] == "control13"]
    extra = [r for r in rows if r["source"] == "supplemental20"]
    assert len(controls) == 60 and len(extra) == 44 and len(rows) == 104
    for group, source in ((controls, control), (extra, overlay)):
        recorded = [r for r in source["journal"] if r["status"] in CLOSED
                    and r.get("admission_source", "control13") == group[0]["source"]]
        assert [r["id"] for r in group] == [r["id"] for r in recorded]
        assert len(set(r["id"] for r in group)) == len(group)
        for row, actual in zip(group, recorded, strict=True):
            assert row["direction"] == actual["direction"]
            assert row["shift_close"] == actual["shift_close_utc"]
            assert row["status"] == actual["status"]
            if group is extra:
                assert row["origin"] == actual["origin_poi"]
                assert all(actual["shift_evidence"].get(k) == v for k, v in row["shift_evidence"].items())
    return extra


def chart_verdict(doc, row):
    # #21 artifact: 100 closed M15 bars in the decision panel. Compare ordering
    # only. Never infer prices or use the subsequent outcome panel.
    if row["origin"]["tf"] == "KEY":
        return "key_unchanged"
    section = doc.split(f'<section id="{row["id"]}">', 1)[1].split("</section>", 1)[0]
    panel = section.split("<h3>15M — at decision</h3>", 1)[1].split("</svg>", 1)[0]
    wicks = re.findall(r'<line x1="([0-9.]+)" x2="[0-9.]+" y1="([0-9.]+)" y2="([0-9.]+)" stroke="#(?:24c6a2|f27777)"', panel)
    assert len(wicks) == 100
    q = row["shift_evidence"]
    start = 100 - (row["issue_close"] - q["swing_at"]) // 900
    end = 100 - (row["issue_close"] - q["touch_at"]) // 900
    assert 0 <= start < end < 100
    for index, color in [(start, "cad7e5"), (end, "f5b84a")]:
        marker = re.search(r'<line x1="([0-9.]+)" x2="[0-9.]+" y1="8" y2="243" stroke="#' + color + '"', panel)
        assert marker and abs(float(wicks[index][0]) - float(marker[1])) < 0.06
    field = 2 if row["direction"] == "long" else 1
    # Screen Y increases downwards. Reject visually ambiguous resolution.
    values = [-float(w[field]) for w in wicks[start + 1:end + 1]]
    assert all(abs(v - values[-1]) > 0.01 for v in values[:-1])
    return "leg_extreme" if at_leg_extreme(row["direction"], values) else "earlier_deeper_extreme"


def cross_check_events(event_path, rows, verdicts):
    # Independent prior #20 log, used exclusively in the offline audit.
    by_shift = {}
    with event_path.open() as stream:
        for line in stream:
            event = json.loads(line)
            by_shift.setdefault((event["direction"], event["shift_close"]), []).append(event)
    alternatives = {}
    for row in rows:
        q = row["shift_evidence"]
        events = by_shift[row["direction"], row["shift_close"]]
        matches = [event for event in events if all(event.get(k) == v for k, v in q.items())
                   and any(item["working_poi"] == row["origin"] for item in old.tda.convert(event))]
        assert len(matches) == 1, row["id"]
        if row["origin"]["tf"] == "KEY":
            continue
        earlier = [e for e in events if e["swing_at"] == q["swing_at"] and e["touch_at"] < q["touch_at"]]
        if not earlier:
            continue
        best = (min if row["direction"] == "long" else max)(earlier, key=lambda e: e["extreme"])
        if at_leg_extreme(row["direction"], [best["extreme"], q["extreme"]]):
            continue
        assert verdicts[row["id"]] == "earlier_deeper_extreme"
        alternatives[row["id"]] = dict(recorded=q["extreme"], earlier=best["extreme"],
                                        earlier_at=best["touch_at"], same_poi=row["origin"] in best["origins"])
    return alternatives


def classify_charts(path, event_path):
    doc = path.read_text()
    rows = audit_rows()
    verdicts = {r["id"]: chart_verdict(doc, r) for r in rows}
    return {
        "source": "GitHub Actions 49106152611, artifact 16672842552, charts.html",
        "scope": "M15 wick ordering only; no price reconstruction or manual ground truth",
        "controls_verified_by_journal_only": 60,
        "decisions": verdicts,
        "event_source": "Actions 48999750583, artifact 16627332258, events.jsonl",
        "matched_events": len(rows),
        "earlier_extremes_in_event_log": cross_check_events(event_path, rows, verdicts),
        "counts": dict(Counter(verdicts.values())),
        "prior_outcomes_after_classification": {
            group: dict(Counter(r["status"] for r in rows if verdicts[r["id"]] == group))
            for group in sorted(set(verdicts.values()))
        },
    }


def verify_exact(history, idx):
    rows = audit_rows()
    expected = json.loads(FIXTURE.read_text())["decisions"]
    decisions = {}
    evidence = []
    for row in rows:
        q = dict(row["shift_evidence"], direction=row["direction"],
                 shift_close=row["shift_close"], working_poi=row["origin"])
        bars = old.base.snapshot_at(history, idx, q["shift_close"])["timeframes"]["15m"]["bars"]
        i = next(i for i, b in enumerate(bars) if b["t"] == q["touch_at"])
        shift = detector.shift_at(bars, i, q["direction"], q["pivot_proxy"])
        assert shift and all(q[k] == v for k, v in shift.items()), row["id"]
        decision = reaction_status(q, history["15m"], idx["15m"])
        decisions[row["id"]] = decision
        facts = {"id": row["id"], "direction": q["direction"], "decision": decision,
                 "touch_at": q["touch_at"], "recorded_extreme": q["extreme"]}
        if decision != "key_unchanged":
            long = q["direction"] == "long"
            field = "l" if long else "h"
            leg = [b for b in bars if q["swing_at"] < b["t"] <= q["touch_at"]]
            extreme = (min if long else max)(leg, key=lambda b: b[field])
            facts.update(leg_extreme=extreme[field], leg_extreme_at=extreme["t"])
            assert (decision == "leg_extreme") == (q["extreme"] == extreme[field])
        evidence.append(facts)
    assert decisions == expected, "OHLC and chart classifications disagree"
    return evidence


if __name__ == "__main__":
    if sys.version_info[:3] != (3, 12, 16) or not __debug__:
        raise RuntimeError("Use Python 3.12.16 with assertions enabled")
    result = classify_charts(Path(sys.argv[1]), Path(sys.argv[2]))
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps(result, indent=2) + "\n")
    print(result["counts"], result["prior_outcomes_after_classification"])
