"""Research #40: source-role admission, explicit Inside Bar veto, and paired replay.
Uses frozen #36 proposals. No production imports beyond frozen research checkout.
No optimization on outcomes; range proxies are observation-only pending recognition validation.
"""
import argparse, json, collections, math, bisect
from pathlib import Path
from unittest.mock import patch
import study36 as s36
from src.okx_structural_trailing_research_v1 import advance as trailing


def lines(p):
    with open(p) as f:
        return [json.loads(l) for l in f if l.strip()]


def inputs(folder):
    base=[]; all36=[]; context=[]; ranges=[]
    for r in lines(folder/'scan30.jsonl'):
        p=dict(r['base'],source36='structural');base.append(p);all36.append(p)
        all36.extend(dict(x,source36='alternative') for x in r['options'] if x!=r['base'])
    context=[dict(p,source36='context') for p in lines(folder/'sources36.jsonl')]
    all36.extend(context)
    for f in ('dev30','devW','dev28'):
        for ps in json.loads((folder/(f+'.json')).read_text()).values():
            for p in ps:ranges.append(dict(p,source36=f))
    all36.extend(ranges)
    return base,context,ranges,all36


def origin_key(p):
    return p['direction'],p['shift_close_utc'],p.get('qm_head',p.get('extreme_open'))


def known_time(p):
    t=p['entry_close_utc'];z=p.get('origin_poi') or {}
    return p['shift_close_utc']<=t and p['poi_available_at']<=t and z.get('available_at',t)<=t


def extra_rejection(p):
    # The archived flags are recognition hypotheses, not manual labels.
    if not known_time(p):return 'future_evidence'
    if p.get('ib_veto') != []:return 'inside_bar_conflict_or_unassessed'
    if p.get('poi_kind')!='IFVG':return 'entry_not_ifvg'
    z=p.get('origin_poi') or {}
    if z.get('tf') not in ('1h','4h','1d') or z.get('kind') not in ('OB','FVG','IFVG','Breaker','Rejection') or z.get('state')!='active' or z.get('direction')!=p['direction']:
        return 'no_active_htf_origin'
    if not set(p.get('tags',[])) & {'POI_plus_fresh_key_sweep','InsideBar'}:
        return 'no_separate_context_role'
    if p.get('shift_tf','15m')!='15m' or p.get('qm_head') is None or p.get('entry_mode')!='pending_limit_at_confirmed_shift':return 'no_causal_m15_qm'
    return None


def role_stream(base,context,ranges):
    by=collections.defaultdict(list)
    for p in context+ranges:
        if known_time(p) and origin_key(p)[2] is not None:by[origin_key(p)].append(p)
    def evidence(p):
        # Context observations cannot change an incumbent's geometry or create a trade.
        observed=[]
        for x in by.get(origin_key(p),[]):
            if x['entry_close_utc']<=p['entry_close_utc']:
                observed.append(dict(model=x['model'],source=x['source36'],ib_veto=x.get('ib_veto'),tags=x.get('tags',[]),origin=x.get('origin_poi'),range_bounds=x.get('range_bounds')))
        return observed
    # A same-head baseline proposal at or before this decision owns the episode.
    earliest={}
    for p in base:
        k=origin_key(p);earliest[k]=min(p['entry_close_utc'],earliest.get(k,math.inf))
    counts=collections.Counter();extras=[]
    for p in context:
        why=extra_rejection(p)
        if why is None and earliest.get(origin_key(p),math.inf)<=p['entry_close_utc']:why='already_core_episode'
        if why is not None:counts[why]+=1;continue
        extras.append(dict(p,role40='context_plus_poi_plus_qm_plus_ifvg',context40=evidence(p)))
    return [dict(p,role40='core',context40=evidence(p)) for p in base]+extras,counts,extras


def compare(a,b):
    def k(r):return tuple(r.get(x) for x in ('id','entry','stop_loss','take_profit','fill_bar'))
    def rows(x):return {k(r):r for r in x if r['status'] in ('win','loss','be')}
    x,y=rows(a),rows(b)
    def d(x,y):
        v=[x[k] for k in x.keys()-y.keys()];return dict(n=len(v),R=sum(r['r_multiple'] for r in v),wins=sum(r['status']=='win' for r in v),ids=[r['id'] for r in v])
    return dict(added=d(y,x),displaced=d(x,y))


def run(folder,history,out,reference=None):
    base,context,ranges,all36=inputs(folder)
    joint,rejections,extras=role_stream(base,context,ranges)
    # Both original dates use one complete 365-day window plus historical warmup.
    h=json.loads(history.read_text());end=h['5m'][-1]['t']+300;start=end-365*86400
    bars=[b for b in h['5m'] if start<=b['t']<end];times=[b['t'] for b in bars]
    s36.base.validate_history(bars,start,end,300)
    out.mkdir(parents=True,exist_ok=True)
    summary={'period':[start,end], 'input_counts':dict(baseline=len(base),total36=len(all36),context=len(context),ranges=len(ranges),extra_role_proposals=len(extras)), 'role_rejections':dict(rejections), 'variants':{}}
    og=s36.fixed
    def manager(mode):
        if mode=='fixed':return og
        target=s36.base.advance if mode=='be' else trailing
        def f(row,window):
            i=bisect.bisect_left(times,window[-1]['t']);return target(row,bars[max(0,i-359):i+1],s36.base.now_at(times[i]+300))
        return f
    refrows={}
    for name,ps,mode,ref in [
        ('original36',all36,'fixed',None),
        ('36_honor_existing_ib_veto',[p for p in all36 if not p.get('ib_veto')],'fixed','original36'),
        ('incumbent_fixed',base,'fixed',None),
        ('role_fixed',joint,'fixed','incumbent_fixed'),
        ('incumbent_be',base,'be',None),
        ('role_be',joint,'be','incumbent_be'),
        ('incumbent_trailing',base,'trail',None),
        ('role_trailing',joint,'trail','incumbent_trailing')]:
        with patch.object(s36,'fixed',manager(mode)):
            stats,rows,audit=s36.replay(ps,bars,start,end)
        if reference and name=='original36':
            old=json.loads(reference.read_text())
            for key in ('orders','closed','wins','losses','be','pnl_pct','pf','dd_closed_pct'):
                assert abs(stats[key]-old[key])<1e-8,(key,stats[key],old[key])
            print('ORIGINAL36_PARITY_OK',flush=True)
        stats['comparison']=compare(refrows[ref],rows) if ref else None
        stats['extra_closed']=sum(r['source36']=='context' and r['status'] in ('win','loss','be') for r in rows)
        refrows[name]=rows
        (out/(name+'.json')).write_text(json.dumps(rows,allow_nan=False))
        summary['variants'][name]=stats
        (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
        print(name, {k:stats[k] for k in ('orders','closed','wins','losses','be','pnl_pct','pf','dd_closed_pct','extra_closed','comparison')},flush=True)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--proposals',type=Path,required=True);p.add_argument('--history',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--reference',type=Path);a=p.parse_args();run(a.proposals,a.history,a.out,a.reference)
