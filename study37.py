"""#37 fixed stop paired comparison. Archived proposals only, never outcomes."""
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path
import json
from study36 import base, fixed, digest

def trial(p, bars, times, cancel):
    t = p['entry_close_utc']
    assert p['cost_bps']==14 and p['shift_close_utc']<=t and p['poi_available_at']<=t
    assert 'market' not in p.get('entry_mode','')
    now=base.now_at(t)
    preview=dict(source=base.VENUE,classification='paper_signal_preview_only',
        execution_enabled=False,generated_at_utc=now.isoformat(),
        decision=p['direction'].upper(),paper_signal=p)
    r=base.admit(preview,[],now,enabled=True)
    if not r:
        return None
    if not cancel:
        r['management']=None
    until=times[-1]+300
    for j in range(bisect_left(times,r['eligible_from']),len(times)):
        window=bars[max(0,j-359):j+1] if cancel and r['status']=='pending' else [bars[j]]
        r=fixed(r,window)
        if r['status'] not in ('pending','open'):
            until=times[j]+300
            break
    return r,until

def priority(p):
    # Frozen #35 selection after structural preference.
    return ('range_bounds' not in p,-len(set(p.get('tags',[]))),bool(p.get('ib_veto')),
            -p['shift_close_utc'],abs(p['take_profit']-p['entry']),-p['poi_available_at'])

def head(p):
    return p['direction'],p.get('extreme_open',p.get('qm_head'))

def portfolio(stream,bars,times,cache,cancel=True):
    by=defaultdict(list)
    for p in stream:
        by[p['entry_close_utc']].append(p)
    eq=peak=1000.
    gain=loss=dd=free=0
    seen,taken=set(),set()
    rows,blocked=[],[]
    for t,opts in sorted(by.items()):
        def block(p,why):
            blocked.append([t,p['group37'],p['model'],p['episode_id'],why])
        if t<free:
            for p in opts: block(p,'occupied')
            continue
        p=next((x for x in opts if x['group37']=='core_struct'),None)
        if p is None:
            available=[]
            for x in opts:
                if head(x) in taken: block(x,'same_head')
                else: available.append(x)
            if len({x['direction'] for x in available})!=1:
                for x in available: block(x,'conflict')
                continue
            p=min(available,key=priority)
            opts=available
        for x in opts:
            if x is not p: block(x,'priority')
        if p['episode_id'] in seen:
            block(p,'repeat')
            continue
        k=(cancel,json.dumps(p,sort_keys=True))
        if k not in cache:
            cache[k]=trial(p,bars,times,cancel)
        if not cache[k]:
            block(p,'admission')
            continue
        r,free=cache[k]
        seen.add(p['episode_id'])
        if p['group37']!='core_struct': taken.add(head(p))
        row=dict(r,group37=p['group37'],plan=p)
        for key in ('quantity_btc','risk_usd','pnl_usd'):
            if key in row: row[key]*=eq/1000
        pnl=row.get('pnl_usd',0)
        rows.append(row)
        gain+=max(0,pnl)
        loss+=max(0,-pnl)
        eq+=pnl
        peak=max(eq,peak)
        dd=max(dd,100*(peak-eq)/peak)
    s=base.stats(rows)
    closed=s['wins']+s['losses']+s['be']
    assert len(rows)+len(blocked)==len(stream)
    return dict(orders=len(rows),closed=closed,wins=s['wins'],wr=s['win_rate_pct'],
                pf=gain/loss if loss else None,pnl=s['pnl_pct'],dd=dd,R=s['total_r'],
                cancelled=s['cancelled'],censored=s['censored'],open=s['open'],pending=s['pending'],
                blocked=Counter(x[-1] for x in blocked)),rows,blocked

def closed_keys(rows):
    return {tuple(r[k] for k in ('id','entry','stop_loss','take_profit','fill_bar')):r
            for r in rows if r['status'] in ('win','loss','be')}

def delta(old,new):
    a,b=closed_keys(old),closed_keys(new)
    def part(d,e):
        v=[d[k] for k in sorted(d.keys()-e.keys())]
        return dict(n=len(v),R=sum(r['r_multiple'] for r in v),ids=[r['id'] for r in v])
    return dict(added=part(b,a),displaced=part(a,b))

def lines(path):
    with open(path) as f:
        for line in f: yield json.loads(line)

def main():
    h=json.loads(Path('history26.json').read_text())
    ref=json.loads(Path('control.json').read_text())
    start,end=map(base.utc_date,(base.START,base.END))
    assert end-start==365*86400
    for tf,(_,step) in base.FRAMES.items():
        assert digest(h[tf])==ref['history'][tf]['sha256']
        base.validate_history(h[tf],base.first_required(start,step),end,step)
    bars=h['5m']
    times=[x['t'] for x in bars]
    core=[dict(x,group37='core_struct') for x in (v['base'] for v in lines('prior/scan30.jsonl'))
          if x['poi_kind']=='IFVG' or x['model']=='SESSION_SWEEP_M15_SHIFT']
    core.extend(dict(x,group37='core_key') for x in lines('plans28.jsonl') if x['origin_poi']['tf']=='KEY')
    groups=defaultdict(list)
    for src in ('dev30','devW','dev28'):
        for vs in json.loads(Path('prior',src+'.json').read_text()).values():
            for p in vs: groups['ranges28' if src=='dev28' else 'ranges32'].append(dict(p,group37=src))
    for p in lines('prior/sources36.jsonl'):
        groups[p['model']].append(dict(p,group37=p['model']))
    out=Path('out37')
    out.mkdir(exist_ok=True)
    cache,summary={},{}
    def run(name,stream,cancel=True,reference=None):
        s,rows,blocked=portfolio(stream,bars,times,cache,cancel)
        if reference is not None:
            s.update(delta(reference,rows))
        print(name, {k:round(v,5) if isinstance(v,float) else v for k,v in s.items()
                     if k not in ('added','displaced','blocked')},flush=True)
        summary[name]=s
        (out/(name+'.json')).write_text(json.dumps(dict(rows=rows,blocked=blocked),allow_nan=False))
        (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
        return rows
    # Calibration against the archived #35C metrics, then change cancellation only.
    run('parity35C',core,False)
    s=summary['parity35C']
    assert (s['orders'],s['closed'],s['wins'])==(85,46,18) and abs(s['pnl']-23.722)<.001 and abs(s['dd']-8.648)<.001,s
    control=run('core37',core)
    for name in ('ranges32','ranges28'): groups.setdefault(name,[])
    for name,extra in sorted(groups.items()):
        assert name.replace('_','').isalnum()
        run('solo_'+name,extra)
        run('paired_'+name,core+extra,reference=control)
    print('PAIRED_CHECK_COMPLETE',len(summary),flush=True)

if __name__=='__main__': main()
