"""Read the original #25 artifact offline; group evidence without inferring validity.
Usage: python research/tda25-audit.py /path/to/unpacked/tda25-results
Outputs JSON to stdout; never changes the trading bot.
"""
import json
import sys
from pathlib import Path
from collections import Counter, defaultdict
from hashlib import sha256

def audit(folder):
    folder = Path(folder)
    raw = (folder / "decisions.json").read_bytes()
    decisions = json.loads(raw)
    control = json.loads((folder / "365-day-tda25-control.json").read_text())
    variant = json.loads((folder / "365-day-tda25A.json").read_text())
    if control["history"] != variant["history"]:
        raise ValueError("unmatched history")
    if len(decisions) != 418:
        raise ValueError("expected original development artifact (418 records)")
    rejected = [r for r in decisions if not r["support"]]
    groups = defaultdict(list)
    for r in decisions:
        groups[(r["direction"], r["shift_close"])].append(r)
    entry_groups = {(r["direction"], r["shift_close"], r["entry"], r["stop"], r["target"]) for r in decisions}
    def summary(j):
        s = j["stats"]
        return {"closed": sum(s[k] for k in ("wins", "losses", "be")),
                "pnl_pct": s["pnl_pct"], "win_rate_pct": s["win_rate_pct"],
                "pf": j["profit_factor_usd"], "drawdown_pct": j["closed_equity_drawdown_pct"]}
    queue = []
    for (direction, shift_close), rows in sorted(groups.items(), key=lambda p:p[0][1]):
        routes = sorted({s for r in rows for s in r["support"]})
        queue.append({"direction":direction, "shift_close":shift_close,
                      "records":len(rows), "any_admitted":bool(routes), "routes":routes,
                      "origins":sorted({r["origin"]["tf"]+":"+r["origin"]["kind"] for r in rows}),
                      "first_decision":min(r["at"] for r in rows),
                      "last_decision":max(r["at"] for r in rows),
                      "expert_label":None,
                      "candidate_records":rows})
    return {"source_artifact":16883451222, "decisions_sha256":sha256(raw).hexdigest(),
            "control":summary(control), "variant":summary(variant),
            "candidate_records":len(decisions), "rejected_records":len(rejected),
            "distinct_direction_shift_close_groups":len(groups),
            "fully_rejected_groups":sum(not item["any_admitted"] for item in queue),
            "unique_direction_shift_entry_stop_target":len(entry_groups),
            "rejected_origin_tf":dict(Counter(r["origin"]["tf"] for r in rejected)),
            "rejected_origin_kind":dict(Counter(r["origin"]["kind"] for r in rejected)),
            "limitations":["Grouping is not a count of valid or profitable setups.",
                           "KEY-only origins are structurally excluded by routes().",
                           "Need source-linked chart labels before changing entry rules.",
                           "No historical funding in original run."],
            "review_queue":queue}

if __name__ == "__main__":
    print(json.dumps(audit(sys.argv[1]), indent=2, allow_nan=False))
