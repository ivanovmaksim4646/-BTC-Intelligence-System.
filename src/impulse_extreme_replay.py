"""Research variant. Preserve the impulse origin used by range_hypotheses."""
from src import edge_alternating_replay as runner
from src.okx_deviation_case_replay import range_hypotheses,confirmed_pivots
import json,sys
from pathlib import Path

def is_extreme(seq,origin,end,up):
    key,extreme=('h',max) if up else ('l',min)
    prices=[v[key] for v in seq if origin<=v['t']<=end]
    return bool(prices) and prices[-1]==extreme(prices)

def filtered(rows,step,at):
    seq=[v for v in rows if v['t']+step<=at]
    pivots={d:confirmed_pivots(seq,step,d,at) for d in ('short','long')}
    accepted=[]
    for b in range_hypotheses(seq,step,at):
        up=b['impulse_direction']=='long'
        end=b['impulse_end']
        origins=[p['pivot_at'] for p in pivots['short' if up else 'long'] if p['pivot_at']<end]
        if origins and is_extreme(seq,origins[-1],end,up):
            accepted.append(b)
    return accepted

if __name__=='__main__':
    from unittest.mock import patch
    h=json.loads(Path(sys.argv[1]).read_text())
    start,end=map(runner.base.utc_date,(runner.base.START,runner.base.END))
    with patch.object(runner.det,'range_hypotheses',filtered):
        ev,counts=runner.generate(h,start,end)
    r=runner.replay(h,start,end,{},ev,'deviation')
    r['scope']='Research only. Alternating boundaries with impulse extreme check.'
    print(r['stats'])
    Path('impulse-study.json').write_text(json.dumps(dict(events=ev,counts=counts,report=r)))
