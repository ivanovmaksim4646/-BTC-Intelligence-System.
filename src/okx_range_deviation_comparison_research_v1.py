"""Annual #17: original #13 portfolio plus causal range-deviation entry routes."""
import argparse,json,hashlib
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from src import okx_live_parity_replay_v1 as base
from src.okx_fvg_width_comparison_research_v1 import run
from src.okx_structural_trailing_research_v1 import advance
from src.okx_range_deviation_research_v1 import augmented_gate,signal_gate,attach_admission,MODELS

ROOT=Path("research/range-deviation-major-liquidity-results")
CONTROL=Path("research/structural-stop-trailing-results/365-day-trailing.json")
def digest(bars):return hashlib.sha256(json.dumps(bars,separators=(",",":"),sort_keys=True).encode()).hexdigest()
def compact(d):
    return {k:d[k] for k in ("stats","orders","closed_equity_drawdown_pct","profit_factor_usd","expectancy_r","max_loss_streak","by_entry_poi")}
def metrics(rows):
    closed=[r for r in rows if r["status"] in ("win","loss","be")]
    return {"orders":len(rows),"filled":sum("fill_bar" in r for r in rows),"closed":len(closed),"stats":base.stats(rows),
            "exit_reasons":dict(Counter(r.get("exit_reason","unknown") for r in closed))}
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode",choices=("smoke","full"),default="smoke")
    args=parser.parse_args()
    start=base.utc_date(base.START if args.mode=="full" else "2026-12-07");end=base.utc_date(base.END)
    control=json.loads(CONTROL.read_text())
    history={tf:base.download(tf,start,end) for tf in base.FRAMES}
    if args.mode=="full":
        assert control["start_utc"]==base.dt.datetime.fromtimestamp(start,base.dt.timezone.utc).isoformat()
        assert control["end_exclusive_utc"]==base.dt.datetime.fromtimestamp(end,base.dt.timezone.utc).isoformat()
        for tf in base.FRAMES:
            if digest(history[tf])!=control["history"][tf]["sha256"]:raise ValueError("control history mismatch "+tf)
    label="365-day-range-deviation" if args.mode=="full" else "smoke-3d"
    admit=base.admit
    with patch.object(base,"advance",advance),patch.object(base,"structural_gate",augmented_gate),patch.object(base,"signal_gate",signal_gate),patch.object(base,"admit",side_effect=lambda *a,**kw:attach_admission(admit,*a,**kw)):
        result=run(history,start,end,label,True)
    result["scope"]="research #17b combined portfolio: #13 plus Fibonacci range and major-liquidity-qualified inside-bar deviations"
    result["policy"]={"range_fib_tf":"4h","fib_levels":[0,.5,1],"impulse_body_break":True,"mirror_both_directions":True,
       "inside_bar_bounds":"inside candle wick extrema, UTC Monday weekly","inside_bar_major_liquidity_required":True,"major_liquidity":"prior UTC D1/W1 extremes and confirmed D1/W1 pivots","before_max_distance_ib_width":1,"after_window":"mother or inside candle; first sweep/body break","range_expiry":"source TF close outside","shift_tf":"15m",
       "range_liquidity_is_origin":True,"external_poi_touch_required":False,"limit_entry_tf":"15m","risk_fraction":.01,
       "minimum_net_rr":2,"fixed_target":"opposite boundary","management":"#13 structural trailing","annual_filled_target":130,"forced_quota":False}
    rows=result["journal"];dev=[r for r in rows if r.get("deviation_model")]
    for r in dev:
        e=r["range_evidence"];long=r["direction"]=="long"
        assert e["confirmed_at"]<=r["deviation_sweep_open"]<r["shift_close_utc"]
        if r["deviation_model"].startswith("IB_"):
            evidence=e["major_liquidity"]
            assert evidence["available_at"]<=e["confirmed_at"]
            assert evidence["relation"] in ("before","after_break","after_sweep")
            if evidence["relation"]=="before":assert 0<evidence["distance"]<=e["high"]-e["low"]
            else:assert e["mother_open"]<=evidence["event_open"]<e["confirmed_at"]
        assert e["low"]<r["entry"]<e["high"]
        assert r["take_profit"]==(e["high"] if long else e["low"])
        assert (r["stop_loss"]<r["deviation_extreme"]<e["low"] if long else r["stop_loss"]>r["deviation_extreme"]>e["high"])
        assert (abs(r["take_profit"]-r["entry"])-r["entry"]*r["cost_bps"]/10000)/(abs(r["entry"]-r["stop_loss"])+r["entry"]*r["cost_bps"]/10000)>=2
    result["activity"]=metrics(rows)
    result["activity"]["filled_target_met"]=result["activity"]["filled"]>=130
    result["deviation"]=metrics(dev)
    result["deviation_by_model"]={k:metrics([r for r in dev if r["deviation_model"]==k]) for k in MODELS}
    result["original_routes"]=metrics([r for r in rows if not r.get("deviation_model")])
    result["inside_bar_by_liquidity_relation"]={k:metrics([r for r in dev if r["range_evidence"].get("major_liquidity",{}).get("relation")==k]) for k in ("before","after_break","after_sweep")}
    base.ROOT=ROOT;base.write_result(result,history)
    if args.mode=="full":
        summary={"control_backtest":13,"history_hash_parity":True,"control":compact(control),"combined":compact(result),
                 **{k:result[k] for k in ("activity","deviation","deviation_by_model","original_routes","inside_bar_by_liquidity_relation","policy")}}
        (ROOT/"365-day-comparison.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
        print("RANGE_DEVIATION_COMPARISON",json.dumps(summary),flush=True)
if __name__=="__main__":main()
