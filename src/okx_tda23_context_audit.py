"""Historical evidence audit. No outcome labels used to construct context."""
import datetime as dt
import hashlib,json
from collections import Counter
from pathlib import Path
from src.okx_tda22_replay import verified_history
from src import okx_live_parity_replay_v1 as base
from src.okx_tda23_context_adapter import TDA
ROOT=Path("research/tda23-context-audit")
ARCHIVE=Path("archive22/research/tda22-results/365-day-tda22A.json")
EXPECTED_BLOB="3f4772b6689c33acdf4444084b6ecd7bc88cd322"
def main():
    raw=ARCHIVE.read_bytes()
    assert hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()==EXPECTED_BLOB
    start,end=base.utc_date(base.START),base.utc_date(base.END)
    history,control=verified_history(start,end)
    engine=TDA(history)
    ROOT.mkdir(parents=True,exist_ok=True)
    stats={}
    with (ROOT/"evidence.jsonl").open("w") as f:
        for name,report in (("13",control),("22A",json.loads(raw))):
            counts=Counter()
            for row in report["journal"]:
                # Use original admission clock, removing frozen two-minute latency.
                at=int(dt.datetime.fromisoformat(row["issued_at_utc"]).timestamp())-base.LATENCY
                assert at%300==0 and row["shift_close_utc"]<=at
                evidence=engine.evaluate(row,at)
                counts["orders"]+=1
                counts[evidence["shift_source"]]+=1
                for m in evidence["deviation_models"]:
                    if m["conservative"]["eligible"]:counts["conservative_geometry"]+=1
                    if any(x["eligible"] for x in m["aggressive"]):counts["aggressive_geometry"]+=1
                f.write(json.dumps(dict(archive=name,id=row["id"],at=at,direction=row["direction"],
                    entry=row["entry"],stop=row["stop_loss"],target=row["take_profit"],
                    context=evidence,actual_outcome=row["status"],actual_r=row.get("r_multiple")),allow_nan=False)+"\n")
            stats[name]=dict(counts)
            print(name,stats[name],flush=True)
    (ROOT/"summary.json").write_text(json.dumps(dict(archives=stats,history_hash_parity=True,
        limits=["Retrospective audit of archived orders, not independent validation or PnL simulation.",
                "M1 history unavailable; W1/D1/H4 range rules are research proxies.",
                "Aggressive route geometry only; no new fills; IFVG/RB origin not validated.",
                "No historical order flow or funding; no original screenshot revalidation.",
                "Unmatched archived supplemental shifts reported, never replaced by hindsight."]),indent=2))
if __name__=="__main__":main()
