"""Read-only paper diagnostics. No order placement or automatic promotion."""
import json
import subprocess
import sys
from pathlib import Path
from collections import Counter
from src.ai_learning_engine_v1 import report, timestamp

GATE = "data/BTC-okx-entry-evidence-gate-v1.json"
VENUE = "OKX BTC-USDT-SWAP"


def audit_order(row, bars):
    start = row.get("eligible_from")
    fill = row.get("fill_bar")
    end = fill if fill is not None else row.get("last_processed")
    if row.get("source") != VENUE or not isinstance(start, int) or not isinstance(end, int):
        return "missing_metadata"
    if start < timestamp(row["issued_at_utc"]) or end < start or start % 300 or end % 300:
        return "check_time"
    if any(bars.get(t) is None for t in range(start, end + 1, 300)):
        return "incomplete_history"
    for t in range(start, end + 1, 300):
        b = bars[t]
        hit = b["l"] <= row["entry"] <= b["h"]
        long = row["direction"] == "long"
        tp = b["h"] >= row["take_profit"] if long else b["l"] <= row["take_profit"]
        sl = b["l"] <= row["stop_loss"] if long else b["h"] >= row["stop_loss"]
        if hit and (tp or sl):
            return "intrabar_ambiguous"
        if hit:
            return "fill_verified" if t == fill else "review_entry_touch"
        if tp or sl:
            if tp and sl:
                return "intrabar_ambiguous"
            reason = "target_before_entry" if tp else "stop_before_entry"
            if row["status"] == "cancelled" and row.get("cancel_reason") == reason and end == t:
                return reason
            return "review_exit_before_fill"
    if fill is not None:
        return "review_missing_fill"
    return "no_touch_observed"


def candidates(gates, orders):
    issued = {(r["direction"], r.get("shift_close_utc")) for r in orders}
    seen = {}
    closes = set()
    for gate in gates:
        close = gate.get("diagnostics", {}).get("latest_m5_close_s")
        if gate.get("source") != VENUE or not isinstance(close, int):
            continue
        closes.add(close)
        for p in gate.get("structural_research", []):
            key = p.get("direction"), p.get("shift_close_utc")
            if key[0] not in ("long", "short") or not isinstance(key[1], int) or key in issued:
                continue
            if not 0 <= close - key[1] < 1800:
                continue
            item = seen.setdefault(key, {"direction": key[0], "shift": key[1], "reasons": set(),
                                         "eligible_seen": False})
            item["eligible_seen"] |= p.get("status") == "paper_candidate"
            item["reasons"].add(p.get("reason") or p.get("status") or "unknown")
    for item in seen.values():
        item["reasons"] = sorted(item["reasons"])
        item["state"] = "review_unissued" if item["eligible_seen"] else "withheld"
        if max(closes) < item["shift"] + 1800:
            item["state"] = "window_open"
    return {"observed_m5": len(closes), "unissued_episodes": list(seen.values()),
            "confirmed_misses": None, "scope": "sampled gates only; manual validation required"}


def review(rows, candles, gates):
    base = report(rows)
    raw = {r["id"]: r for r in rows if isinstance(r, dict) and r.get("paper_only") is True}
    orders = [raw[x["id"]] for x in base["experience"]]
    bars = {}
    for b in candles:
        t = b["t"]
        if t in bars and bars[t] != b:
            bars[t] = None
        else:
            bars[t] = b
    checks = {r["id"]: audit_order(r, bars) for r in orders}
    base["order_checks"] = checks
    base["check_counts"] = dict(Counter(checks.values()))
    base["candidate_review"] = candidates(gates, orders)
    verified = [r for r in orders if checks[r["id"]] == "target_before_entry"]
    samples = []
    for r in verified:
        start = r["last_processed"] + 300
        window = [bars.get(t) for t in range(start, start + 3600, 300)]
        if all(window):
            samples.append(dict(id=r["id"], start=start,
                                returned=any(b["l"] <= r["entry"] <= b["h"] for b in window)))
    base["hypothesis"] = dict(question="Does the limit trade again within 60 minutes after TP-first cancellation?",
                              verified=len(verified), complete=len(samples), samples=samples,
                              returns=sum(s["returned"] for s in samples), inferred_profit=None,
                              status="descriptive_only")
    return base


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def main():
    root = Path(sys.argv[1])
    data = root / "data"
    rows = json.loads((data / "BTC-forward-paper-journal-v1.json").read_text())
    candles = [json.loads(line) for line in (data / "BTC-okx-m5-closed-history-v1.jsonl").read_text().splitlines() if line]
    revisions = git(root, "log", "-48", "--format=%H", "--", GATE).splitlines()
    gates = [json.loads(git(root, "show", rev + ":" + GATE)) for rev in revisions]
    result = review(rows, candles, gates)
    result["source_commit"] = git(root, "rev-parse", "HEAD")
    result["gate_revisions"] = revisions
    Path("order-review.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(result["status_counts"], result["check_counts"], result["hypothesis"]["complete"])


if __name__ == "__main__":
    main()
