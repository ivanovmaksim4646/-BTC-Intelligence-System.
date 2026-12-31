"""One chronological portfolio, paper only. No imports from live collectors."""
from collections import Counter, defaultdict
from pathlib import Path
import json
from src import okx_live_parity_replay_v1 as base
from src.okx_tda_v18_pnl import digest
from src.okx_fvg_width_research_v1 import allowed

def candidates():
    with open('scan30.jsonl') as stream:
        for line in stream:
            x=json.loads(line)
            yield dict(x['base'],source36='structural')
            for p in x['options']:
                if p!=x['base']:
                    yield dict(p,source36='alternative')
    with open('sources36.jsonl') as stream:
        for line in stream:
            yield dict(json.loads(line),source36='context')
    for file in ('dev30','devW','dev28'):
        for plans in json.loads(Path(file+'.json').read_text()).values():
            for p in plans:
                yield dict(p,source36=file)

def fixed(row,bars):
    # Keep pending FTA cancellation. Disarm BE only AFTER a fill.
    state=row if row['status']=='pending' else dict(row,management=None)
    r=base.advance(state,bars,base.now_at(bars[-1]['t']+300))
    if r['stop_loss']!=row['stop_loss'] or r.get('active_stop_loss',r['stop_loss'])!=row['stop_loss'] or r.get('be_trigger'):
        raise ValueError('stop changed')
    return r

def admit(p):
    t=p['entry_close_utc']
    if not (p['cost_bps']==14 and p['shift_close_utc']<=t and p['poi_available_at']<=t
            and p.get('entry_mode','pending_limit_at_confirmed_shift')=='pending_limit_at_confirmed_shift'):
        return None
    if p.get('origin_poi',{}).get('available_at',0)>t:
        return None
    if 'poi_low' in p and not allowed(dict(kind=p['poi_kind'],low=p['poi_low'],high=p['poi_high']),
                                     {'15m':900,'1h':3600}.get(p.get('htf'))):
        return None
    now=base.now_at(t)
    return base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',
        execution_enabled=False,generated_at_utc=now.isoformat(),decision=p['direction'].upper(),
        paper_signal=p),[],now,enabled=True)

def rank(p):
    core=p['model']=='SESSION_SWEEP_M15_SHIFT' or (p['model']=='MTF_POI_QM_M15' and p['poi_kind']=='IFVG')
    tier=0 if core else 1 if p['model'].startswith(('KEY_', 'MAJOR_')) else 2 if p['source36'] in ('dev30','devW') else 4 if p['source36']=='dev28' else 3
    return tier,-p['shift_close_utc'],abs(p['entry']-p['take_profit']),p['model'],p['entry'],p['stop_loss']

def replay(stream,bars,start,end,admission_gate=None,pending_review=None):
    base.validate_history(bars,start,end,300)
    by=defaultdict(list)
    for p in stream:
        t=p['entry_close_utc']
        if start<=t<end and t%300==0:
            by[t].append(p)
    counts=Counter()
    seen=set()
    rows=[]
    audit=[]
    current=None
    equity=peak=1000.
    dd=gain=loss=0.
    for i,b in enumerate(bars):
        t=b['t']
        if current and current['status']=='pending' and pending_review is not None:
            evidence=pending_review(current,t)
            if evidence:
                rows.append(dict(current,status='cancelled',cancel_reason='htf_thesis_changed',cancelled_at=t,review41=evidence))
                counts['htf_pending_cancel']+=1
                audit.append(dict(t=t,reason='htf_pending_cancel',id=current['id'],evidence=evidence))
                current=None
        if current is None and t in by:
            choices={}
            for p in sorted(by[t],key=rank):
                r=admit(p)
                if not r:
                    counts['invalid']+=1
                    continue
                if p['episode_id'] in seen:
                    counts['repeat']+=1
                    continue
                if admission_gate is not None and (evidence:=admission_gate(p,t)):
                    counts['htf_admission_veto']+=1
                    audit.append(dict(t=t,reason='htf_admission_veto',episode=p['episode_id'],evidence=evidence))
                    continue
                key=(p['direction'],p['shift_close_utc'],p['entry'],p['stop_loss'],p['take_profit'])
                if key in choices:
                    counts['duplicate']+=1
                    choices[key][1]['evidence36'].append(p)
                    continue
                choices[key]=(p,dict(r,evidence36=[p]))
            if len({k[0] for k in choices})>1:
                counts['conflict']+=len(choices)
                audit.append(dict(t=t,reason='conflict',models=[p['model'] for p,r in choices.values()]))
            elif choices:
                p,current=next(iter(choices.values()))
                counts['competing']+=len(choices)-1
                seen.update(x['episode_id'] for x in current['evidence36'])
                for field in ('quantity_btc','risk_usd'):
                    current[field]*=equity/1000
                current['source36']=p['source36']
        elif t in by:
            counts['busy']+=len(by[t])
            audit.append(dict(t=t,reason='busy',models=[p['model'] for p in by[t]]))
        if current and t>=current['eligible_from']:
            current=fixed(current,bars[max(0,i-359):i+1] if current['status']=='pending' else [b])
            if current['status'] not in ('pending','open'):
                rows.append(current)
                pnl=current.get('pnl_usd',0)
                equity+=pnl
                gain+=max(0,pnl)
                loss+=max(0,-pnl)
                peak=max(peak,equity)
                dd=max(dd,100*(peak-equity)/peak)
                current=None
    if current:
        rows.append(current)
    grouped=defaultdict(list)
    for r in rows:
        grouped[r['model']].append(r)
    closed=[r for r in rows if r['status'] in ('win','loss','be')]
    stats=dict(base.stats(rows),orders=len(rows),closed=len(closed),dd_closed_pct=dd,
        pf=gain/loss if loss else None,counts=counts,
        attribution={k:dict(orders=len(v),statuses=Counter(r['status'] for r in v),
                            net_R=sum(r.get('r_multiple',0) for r in v)) for k,v in grouped.items()})
    return stats,rows,audit

if __name__=='__main__':
    h=json.loads(Path('history26.json').read_text())
    control=json.loads(Path('control.json').read_text())
    start,end=map(base.utc_date,(base.START,base.END))
    for tf in base.FRAMES:
        if digest(h[tf])!=control['history'][tf]['sha256']:
            raise ValueError(tf)
    result=replay(candidates(),[b for b in h['5m'] if start<=b['t']<end],start,end)
    Path('out36').mkdir(exist_ok=True)
    for name,value in zip(('summary','orders','audit'),result):
        Path('out36',name+'.json').write_text(json.dumps(value,indent=2,allow_nan=False))
    print(result[0])

