"""Separate price geometry experiment. Never writes live state or trains on paper outcomes."""
import hashlib, json, math, sys
from pathlib import Path
from src.ai_learning_engine_v1 import timestamp, fit, predict, walk_forward, STATES, MIN_TRAIN
from src.ai_order_review import VENUE

ARCHIVE = 'research/tda21-results/365-day-tda21-all.json'
CUTOFF = timestamp("2026-11-29T00:00:00Z")

def geometry(r):
    sign = {'long':1,'short':-1}[r['direction']]
    e = r['entry']
    risk = sign*(e-r['stop_loss'])
    gain = sign*(r['take_profit']-e)
    if not all(math.isfinite(x) and x>0 for x in (e,risk,gain)):
        raise ValueError('invalid levels')
    return dict(bias=1.,long=float(sign==1),width_pct=100*risk/e,rr=gain/risk)

def samples(rows):
    seen = set()
    for r in rows:
        if not r.get('paper_only') or r['source']!=VENUE or r['status'] not in STATES:
            continue
        issued = timestamp(r['issued_at_utc'])
        closed = timestamp(r['closed_at'])
        if r['episode_id'] in seen or not issued <= r['fill_bar'] < closed:
            raise ValueError('duplicate or invalid chronology')
        seen.add(r['episode_id'])
        if not math.isclose(r['r_multiple'],r['pnl_usd']/r['risk_usd'],abs_tol=1e-6):
            raise ValueError('inconsistent R')
        yield dict(id=r['id'],issued=issued,closed=closed,features=geometry(r),realized_r=r['r_multiple'])

def run(root, paper, review):
    raw = (root/ARCHIVE).read_bytes()
    if hashlib.sha256(raw).hexdigest()!='3bfcbea0d390c88ceccf26833f18b3e6613a33410739675bbcde6e0f428f4d5f':
        raise ValueError('archive mismatch')
    history=sorted((x for x in samples(json.loads(raw)['journal']) if x['closed']<CUTOFF),key=lambda x:x['issued'])
    if len(history)<MIN_TRAIN:
        raise ValueError('insufficient history')
    wf=walk_forward(history)
    w=fit(history)
    baseline=sum(x['realized_r'] for x in history)/len(history)
    forward=[dict(id=x['id'],estimate=predict(w,x['features']),actual=x['realized_r'])
             for x in samples(paper) if x['issued']>=CUTOFF and review['order_checks'].get(x['id'])=='fill_verified']
    def mae(key):
        return sum(abs(x['actual']-x.get(key,baseline)) for x in forward)/len(forward) if forward else None
    return dict(hypothesis='Entry distance, direction and planned gross RR reduce absolute net R error vs prior mean',
                historical_count=len(history),temporal_test=wf,weights=w,paper=forward,
                paper_mae=mae('estimate'),paper_mean_mae=mae('baseline'),paper_mean=baseline,
                source_commit=review['source_commit'],promotion=False,
                scope='Retrospective shadow transfer; different policies. Does not certify recognition or profitability.')

if __name__=='__main__':
    paper=json.loads((Path(sys.argv[2])/'data/BTC-forward-paper-journal-v1.json').read_text())
    res=run(Path(sys.argv[1]),paper,json.loads(Path('order-review.json').read_text()))
    Path('shadow.json').write_text(json.dumps(res,indent=2,allow_nan=False))
