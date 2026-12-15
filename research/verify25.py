"""Independent accounting check of a pair of downloaded #25 journals."""
import json,sys,math
from pathlib import Path

def verify(d):
    rows=[r for r in d['journal'] if r['status'] in {'win','loss','be'}]
    assert len({r['id'] for r in rows})==len(rows)
    equity=peak=d['stats']['initial_equity_usd']
    pos=neg=dd=wins=0
    last=0
    for r in rows:
        assert last<=r['fill_bar']<r['closed_at']
        last=r['closed_at']
        pnl=r['pnl_usd']
        assert math.isclose(r['risk_usd'],equity*.01,abs_tol=1e-6)
        assert math.isclose(r['r_multiple']*r['risk_usd'],pnl,abs_tol=1e-6)
        wins+=r['status']=='win'
        equity+=pnl
        pos+=max(pnl,0)
        neg+=max(-pnl,0)
        peak=max(peak,equity)
        dd=max(dd,100*(peak-equity)/peak)
    metrics=[len(rows),100*(equity/d['stats']['initial_equity_usd']-1),100*wins/len(rows),pos/neg,dd]
    expected=[sum(d['stats'][k] for k in ('wins','losses','be')),d['stats']['pnl_pct'],d['stats']['win_rate_pct'],d['profit_factor_usd'],d['closed_equity_drawdown_pct']]
    for a,b in zip(metrics,expected):
        if not math.isclose(a,b,abs_tol=1e-7): raise ValueError((a,b))
    return metrics

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    for folder in sys.argv[1:]:
        a,b=[json.loads((Path(folder)/('365-day-tda25'+suffix+'.json')).read_text()) for suffix in ('-control','A')]
        assert a['history']==b['history'] and len(a['history'])==4
        x,y=verify(a),verify(b)
        print(folder,x,y,all(i<j for i,j in zip(x[:4],y[:4])) and y[4]<=x[4])
