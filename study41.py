"""Research-only #41: causal HTF context and pending thesis review.
A strict, predeclared hypothesis, not a validated ICT range detector.
No new order is synthesized from context; filled positions untouched.
"""
import argparse, bisect, json
from pathlib import Path
from unittest.mock import patch
import study36 as s36
from study40 import inputs, compare
from src.okx_market_context_v1 import report_structure
from src.okx_structural_trailing_research_v1 import advance as trailing

STEPS={'1d':86400,'4h':14400,'1h':3600}

def daily(bars):
    groups={}
    for b in bars:groups.setdefault(b['t']//86400*86400,[]).append(b)
    result=[]
    for t,bs in sorted(groups.items()):
        if [b['t'] for b in bs]!=list(range(t,t+86400,14400)):continue
        result.append(dict(t=t,o=bs[0]['o'],h=max(b['h'] for b in bs),l=min(b['l'] for b in bs),c=bs[-1]['c']))
    return result

class Context:
    def __init__(self,h):
        self.bars={'1d':daily(h['4h']),'4h':h['4h'],'1h':h['1h']}
        self.times={tf:[b['t']+STEPS[tf] for b in bs] for tf,bs in self.bars.items()}
        self.cache={}
    def snapshot(self,t):
        out={}
        for tf,step in STEPS.items():
            n=bisect.bisect_right(self.times[tf],t)
            key=(tf,n)
            if key not in self.cache:
                bs=self.bars[tf][max(0,n-299):n]
                value=dict(direction=None,close=None,state='insufficient')
                if len(bs)>=20 and all(b['t']-a['t']==step for a,b in zip(bs,bs[1:])):
                    q=report_structure(bs,step)
                    value=dict(direction=q['report_bias']['confirmed_trend'],close=bs[-1]['t']+step,state=q['protected_context']['state'])
                self.cache[key]=value
            v=self.cache[key]
            out[tf]=dict(v) if v['close'] is not None and t-v['close']<step else dict(direction=None,close=None,state='missing_or_stale')
        return out

def opposed(context,direction):
    reverse='short' if direction=='long' else 'long'
    return all(context[tf]['direction']==reverse for tf in STEPS)

def entry_gate(ctx,p,t):
    now=ctx.snapshot(t)
    return dict(asof=t,frames=now) if opposed(now,p['direction']) else None

def pending_gate(ctx,row,t):
    if row['status']!='pending':return None
    original=row['evidence36'][0]['entry_close_utc']
    if t<=original:return None
    before,now=ctx.snapshot(original),ctx.snapshot(t)
    reverse='short' if row['direction']=='long' else 'long'
    if (opposed(now,row['direction']) and before['4h']['direction']!=reverse
        and before['4h']['close'] is not None and now['4h']['close']>before['4h']['close']):
        return dict(asof=t,issued=original,before=before,frames=now)
    return None

def run(folder,history,out,reference=None):
    base,_,_,_=inputs(folder)
    h=json.loads(history.read_text())
    end=h['5m'][-1]['t']+300;start=end-365*86400
    bars=[b for b in h['5m'] if start<=b['t']<end];times=[b['t'] for b in bars]
    s36.base.validate_history(bars,start,end,300)
    ctx=Context(h);out.mkdir(parents=True,exist_ok=True)
    def manager(row,window):
        i=bisect.bisect_left(times,window[-1]['t'])
        return trailing(row,bars[max(0,i-359):i+1],s36.base.now_at(times[i]+300))
    summary=dict(period=[start,end],hypothesis='explicit simultaneous D1/H4/H1 opposite confirmed trend; mixed/unknown not veto',variants={})
    control=None
    for name,e,p in [('control',False,False),('entry_context',True,False),('pending_context',False,True),('combined',True,True)]:
        with patch.object(s36,'fixed',manager):
            stats,rows,audit=s36.replay(base,bars,start,end,
                admission_gate=(lambda p,t:entry_gate(ctx,p,t)) if e else None,
                pending_review=(lambda r,t:pending_gate(ctx,r,t)) if p else None)
        if control is None:
            control=rows
            if reference:
                ref=json.loads(reference.read_text())['variants']['incumbent_trailing']
                for k in ('orders','closed','wins','losses','be','pnl_pct','pf','dd_closed_pct'):
                    assert abs(stats[k]-ref[k])<1e-8,(k,stats[k],ref[k])
                print('BASELINE40_PARITY_OK',flush=True)
        stats['comparison']=compare(control,rows)
        summary['variants'][name]=stats
        (out/(name+'.json')).write_text(json.dumps(dict(rows=rows,audit=audit),allow_nan=False))
        (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
        print(name,{k:stats[k] for k in ('orders','closed','wins','losses','pnl_pct','pf','dd_closed_pct','counts')},flush=True)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('proposals','history','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--reference',type=Path);a=p.parse_args()
    run(a.proposals,a.history,a.out,a.reference)
