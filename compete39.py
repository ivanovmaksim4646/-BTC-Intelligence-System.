"""Chronological research replay of pending-order reconsideration using only
pre-existing, validated candidate stream. Never touch a filled order.
"""
from collections import defaultdict,Counter
from pathlib import Path
import json
from study37 import base,fixed,priority,head
from replan39 import Context,stream_from,metrics

def simulate(stream,h,replace=False):
    ctx=Context(h)
    by=defaultdict(list)
    for p in stream:by[p['entry_close_utc']].append(p)
    bars=h['5m'];seen=set();taken=set();rows=[];eq=1000.;current=None;scheduled=None
    audit=Counter()
    def finish(r):
        nonlocal eq
        eq+=r.get('pnl_usd',0)
        rows.append(r)
    def admit(p):
        t=p['entry_close_utc']
        r=base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
            generated_at_utc=base.now_at(t).isoformat(),decision=p['direction'].upper(),paper_signal=p),[],base.now_at(t),enabled=True)
        if r:
            for k in ('quantity_btc','risk_usd'):r[k]*=eq/1000
            r.update(plan=p,group37=p['group37'])
        return r
    def select(opts):
        p=next((x for x in opts if x['group37']=='core_struct'),None)
        if p is None:
            v=[x for x in opts if head(x) not in taken]
            if len({x['direction'] for x in v})!=1:return None
            p=min(v,key=priority)
        return p if p['episode_id'] not in seen else None
    def activate(p):
        r=admit(p)
        if r:
            seen.add(p['episode_id'])
            if p['group37']!='core_struct':taken.add(head(p))
        return r
    for i,b in enumerate(bars):
        t=b['t']
        # All decisions at this timestamp use data through the previous bar.
        if scheduled and scheduled[0]==t:
            p=scheduled[1];scheduled=None
            if current and current['status']=='pending':
                new=activate(p)
                if new:
                    finish(dict(current,status='cancelled',cancel_reason='new_validated_plan_after_fta',cancelled_at=t))
                    new['replaces']=current['id'];current=new
                    audit['replacement']+=1
            elif not current:
                current=activate(p)
        opts=by.get(t)
        if opts:
            if current is None:
                p=select(opts)
                if p:current=activate(p)
            elif replace and current['status']=='pending' and scheduled is None and i>0:
                p=select(opts)
                if p and p['episode_id']!=current['episode_id'] and p['shift_close_utc']>current['shift_close_utc']:
                    price=bars[i-1]['c'];old=current['direction'];sgn=1 if old=='long' else -1
                    moved=sgn*(price-current['entry'])>=abs(current['entry']-current['stop_loss'])
                    fta= 'pre_entry_fta_bar' in current or sgn*(price-current['fta'])>=0
                    same=p['direction']==old
                    global_shift=not same and ctx.changed(t,old,current['plan']['entry_close_utc'],('1w','1d','4h'))
                    if moved and fta and (same or global_shift):
                        q=1 if p['direction']=='long' else -1
                        # Require newer validated candidate and closer pullback
                        # on correct side of the price; old target still unresolved.
                        if (q*(price-p['entry'])>0 and q*(p['take_profit']-price)>0 and
                            abs(price-p['entry'])<abs(price-current['entry']) and admit(p)):
                            scheduled=(t+300,p)
                            audit['scheduled']+=1
        if current and t>=current['eligible_from']:
            current=fixed(current,bars[max(0,i-359):i+1] if current['status']=='pending' else [b])
            if current['status'] not in ('pending','open'):
                finish(current);current=None
    if current:rows.append(current)
    result=metrics(rows);result['replacement_events']=dict(audit)
    return result,rows

if __name__=='__main__':
    import sys
    h=json.loads(Path(sys.argv[1]).read_text());stream=stream_from(sys.argv[2]);ref=json.loads(Path(sys.argv[3]).read_text())['rows']
    # Preserve exact core stream annual boundaries.
    start=ref[0]['plan']['entry_close_utc']-7*86400
    end=h['5m'][-1]['t']+300
    stream=[p for p in stream if start<=p['entry_close_utc']<end]
    a,old=simulate(stream,h)
    assert [(r['id'],r['status']) for r in old]==[(r['id'],r['status']) for r in ref],(len(old),len(ref))
    b,new=simulate(stream,h,replace=True)
    print(json.dumps(dict(control=a,competition=b),indent=2))
    Path(sys.argv[4]).write_text(json.dumps(dict(control=a,competition=b,rows=new),allow_nan=False))
