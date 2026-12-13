"""Replay contact and supplied Shift anchors on archived historical OHLC, no PnL."""
import json
from collections import Counter
from pathlib import Path
from src import okx_tda22_replay as replay
from src.tda_contact_evidence import contact_episodes, shift_evidence

def main():
    base=replay.base
    history, _=replay.verified_history(base.utc_date(base.START),base.utc_date(base.END))
    idx=base.indexes(history)
    rows=json.loads(Path("research/tda21-entry-audit/evidence.json").read_text())
    result=[]
    for row in rows:
        q=row.get("shift_evidence") or {}
        z=row.get("origin") or {}
        at=row["shift_close"]
        out={"id":row["id"],"source":row["source"],"decision_at":at,"expert_label":None}
        if not all(k in q for k in ("swing_at","touch_at","swing_level","pivot_proxy")) or not all(k in z for k in ("low","high","available_at","direction")):
            out["status"]="insufficient_archived_anchor";result.append(out);continue
        bars=base.snapshot_at(history,idx,at)["timeframes"]["15m"]["bars"]
        episodes=contact_episodes(bars,z,at)
        ep=next((e for e in episodes if e["first_touch"]<=q["touch_at"]<=e["last_touch"]),None)
        out["contact"]=ep
        out["anchor"]=shift_evidence(bars,row["direction"],q["swing_at"],q["swing_level"],q["swing_at"]+(q["pivot_proxy"]+1)*900,q["touch_at"],at)
        out["status"]="evidence_checked" if ep else "contact_not_reproduced"
        result.append(out)
    report={"scope":"OHLC evidence only; supplied swing anchors, no expert labels, no financial replay","counts":dict(Counter(r["status"] for r in result)),"anchor_counts":dict(Counter(r["anchor"]["status"] for r in result if "anchor" in r)),"rows":result}
    p=Path("research/tda-recognition-contract/ohlc-review.json");p.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="rows"}),flush=True)
if __name__=="__main__":main()
