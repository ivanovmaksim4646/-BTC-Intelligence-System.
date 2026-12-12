"""Research #16: IFVG entry eligibility before production ranking, #13 management."""
import argparse, json, hashlib
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from src import okx_live_parity_replay_v1 as base
from src.okx_fvg_width_comparison_research_v1 import run
from src.okx_structural_trailing_research_v1 import advance

ROOT=Path("research/ifvg-only-results")
CONTROL=Path("research/structural-stop-trailing-results/365-day-trailing.json")
ORIGINAL=base.signal_gate

def ifvg_gate(confluence,gate,now=None):
    if not isinstance(gate,dict):
        return ORIGINAL(confluence,gate,now)
    filtered={**gate,"structural_research":[p for p in gate.get("structural_research",[]) if isinstance(p,dict) and p.get("poi_kind")=="IFVG"]}
    return ORIGINAL(confluence,filtered,now)

def digest(bars):
    return hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def compact(d):
    return {k:d[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    start=base.utc_date(base.START if args.mode=="full" else "2026-12-07")
    end=base.utc_date(base.END)
    control=json.loads(CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    if args.mode=="full":
        assert control["start_utc"]==base.dt.datetime.fromtimestamp(start,base.dt.timezone.utc).isoformat()
        assert control["end_exclusive_utc"]==base.dt.datetime.fromtimestamp(end,base.dt.timezone.utc).isoformat()
        for tf in base.FRAMES:
            if digest(history[tf])!=control["history"][tf]["sha256"]:raise ValueError("control history mismatch "+tf)
    label="365-day-ifvg-only" if args.mode=="full" else "smoke-3d"
    with patch.object(base,"advance",advance),patch.object(base,"signal_gate",ifvg_gate):
        result=run(history,start,end,label,True)
    result["scope"]="research #16 IFVG entries only, #13 structural trailing and #9 width eligibility; origin POIs unchanged"
    result["entry_filter"]={"entry_poi_kind":"IFVG","before_ranking":True,"origin_filter_changed":False,"annual_filled_target":130,"forced_quota":False}
    result["management_policy"]={"early_market_exit":False,"tp_fixed":True,"automatic_be":False,"continuation_tf":"15m","buffer_bps":3}
    rows=result["journal"]
    assert all(r["poi_kind"]=="IFVG" for r in rows)
    closed=[r for r in rows if r["status"] in ("win","loss","be")]
    for r in rows:
        for t in r.get("trail_history",[]):
            assert t["protected_swing_open"]>t["broken_swing_open"]>=r["fill_bar"]+300
            assert t["effective_from"]==t["confirmed_close"]
            assert t["new_stop"]>t["old_stop"] if r["direction"]=="long" else t["new_stop"]<t["old_stop"]
    result["exit_reasons"]=dict(Counter(r.get("exit_reason","unknown") for r in closed))
    result["stop_moves"]=sum(len(r.get("trail_history",[])) for r in rows)
    result["trailed_orders"]=sum(bool(r.get("trail_history")) for r in rows)
    result["activity"]={"admitted_orders":len(rows),"unique_admitted_episodes":len({r.get("episode_id",r["id"]) for r in rows}),"filled_orders":sum("fill_bar" in r for r in rows),"closed_trades":len(closed),"ambiguous_or_censored":result["stats"]["censored"],"cancelled":result["stats"]["cancelled"]}
    base.ROOT=ROOT
    base.write_result(result,history)
    if args.mode=="full":
        result["activity"]["filled_target_met"]=result["activity"]["filled_orders"]>=130
        summary={"control_backtest":13,"history_hash_parity":True,"control":compact(control),"ifvg_only":compact(result),"activity":result["activity"],"exit_reasons":result["exit_reasons"],"stop_moves":result["stop_moves"],"trailed_orders":result["trailed_orders"],"by_model_entry_tf_kind":result["by_model_entry_tf_kind"]}
        (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
        print("IFVG_ONLY_COMPARISON",json.dumps(summary),flush=True)

if __name__=="__main__":main()
