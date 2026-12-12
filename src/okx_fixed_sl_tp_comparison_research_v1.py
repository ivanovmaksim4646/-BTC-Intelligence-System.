"""Annual-only #15, fixed initial SL and TP; verified #13 control."""
import argparse, hashlib, json
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as base
from src.okx_fvg_width_comparison_research_v1 import run
from src.okx_fixed_sl_tp_research_v1 import advance

ROOT=Path("research/fixed-sl-tp-results")
CONTROL=Path("research/structural-stop-trailing-results/365-day-trailing.json")
def digest(bars):
    return hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    start=base.utc_date(base.START if args.mode=="full" else "2026-12-07")
    end=base.utc_date(base.END)
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    control=json.loads(CONTROL.read_text())
    if args.mode=="full":
        assert control["start_utc"]==base.dt.datetime.fromtimestamp(start,base.dt.timezone.utc).isoformat()
        assert control["end_exclusive_utc"]==base.dt.datetime.fromtimestamp(end,base.dt.timezone.utc).isoformat()
        for tf in base.FRAMES:
            if digest(history[tf])!=control["history"][tf]["sha256"]:raise ValueError("control history mismatch "+tf)
    label="365-day-fixed" if args.mode=="full" else "smoke-3d"
    with patch.object(base,"advance",advance):
        result=run(history,start,end,label,True)
    result["scope"]="research #15 fixed initial SL and TP; #9 width-filtered admission"
    result["management_policy"]={"early_market_exit":False,"tp_fixed":True,"sl_fixed":True,"automatic_be":False,"max_moves":0}
    rows=result["journal"]
    closed=[r for r in rows if r["status"] in ("win","loss","be")]
    for r in rows:
        assert not r.get("trail_history") and not r.get("be_trigger")
        assert r.get("active_stop_loss",r["stop_loss"])==r["stop_loss"]
    result["exit_reasons"]=dict(Counter(r.get("exit_reason","unknown") for r in closed))
    result["trailed_orders"]=sum(bool(r.get("trail_history")) for r in rows)
    result["stop_moves"]=sum(len(r.get("trail_history",[])) for r in rows)
    result["positive_trailing_exits"]=sum(r.get("exit_reason")=="trailing_sl" and r["r_multiple"]>0 for r in closed)
    result["negative_trailing_exits"]=sum(r.get("exit_reason")=="trailing_sl" and r["r_multiple"]<0 for r in closed)
    result["realized_win_R_buckets"]=dict(Counter("under_1.5" if r["r_multiple"]<1.5 else "1.5_to_2" if r["r_multiple"]<2 else "2_to_3" if r["r_multiple"]<3 else "3_to_5" if r["r_multiple"]<5 else "5_or_more" for r in closed if r["status"]=="win"))
    base.ROOT=ROOT;base.write_result(result,history)
    if args.mode=="full":
        def compact(d):
            return {k:d[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}
        summary={"control_backtest":13,"history_hash_parity":True,"control":compact(control),"fixed":compact(result),
                 **{k:result[k] for k in ("exit_reasons","trailed_orders","stop_moves","positive_trailing_exits","negative_trailing_exits","realized_win_R_buckets","by_model_entry_tf_kind")}}
        (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
        print("FIXED_SL_TP_COMPARISON",json.dumps(summary),flush=True)
if __name__=="__main__":main()
