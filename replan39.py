"""Research only. Causal re-review of unfilled plans, one successor per episode.
No Telegram/live imports or writes. Uses existing #37 pending and fixed-stop engine.
"""
from bisect import bisect_left,bisect_right
from collections import Counter
import json
from pathlib import Path
from statistics import median
from src.okx_entry_evidence_gate_v1 import prior_poi_zones,confirmed_pivots
from src.okx_market_context_v1 import fresh_structure_break
from src.okx_deviation_case_replay import fta_context
from src.okx_tda23_inside_context import aggregate,DAY,WEEK,MONDAY_OFFSET
from study37 import base, fixed, portfolio, digest

STEPS={'5m':300,'15m':900,'1h':3600,'4h':14400,'1d':86400,'1w':604800}
# Frozen before seeing replay outcomes. Revisit as a hypothesis if results fail.
MIN_MOVE_R=1.
MAX_WATCH=48*3600
MAX_ZONE_AGE=7*86400
COST=14

def strict_inside(a,b):
    return a['l']<=b['l']<=b['h']<=a['h'] and (a['l']<b['l'] or b['h']<a['h'])
def mother_event(a,b):
    if strict_inside(a,b):return 'inside'
    if a['l']<=b['l'] and b['h']>a['h'] and a['l']<=b['c']<=a['h']:return 'upper_sweep_reclaim'
    if b['l']<a['l'] and b['h']<=a['h'] and a['l']<=b['c']<=a['h']:return 'lower_sweep_reclaim'
    if b['l']<a['l'] and b['h']>a['h']:return 'both_edges_ambiguous'
    return 'other'
def momentum(seq):
    if len(seq)<24:return None
    def spans(s):return [b['h']-b['l'] for b in s]
    old=median(spans(seq[-24:-6]));recent=median(spans(seq[-6:]));net=seq[-1]['c']-seq[-7]['c']
    travelled=sum(abs(b['c']-a['c']) for a,b in zip(seq[-7:],seq[-6:]))
    return dict(range_ratio=recent/old if old else None,efficiency=abs(net)/travelled if travelled else 0,
                direction=(net>0)-(net<0),absorption=None)
def rr(e,s,t):
    cost=e*COST/10000
    return (abs(t-e)-cost)/(abs(e-s)+cost)
def valid_geometry(d,e,s,t):
    return (s<e<t if d=='long' else t<e<s) and rr(e,s,t)>=2
class Context:
    def __init__(self,h):
        self.h=dict(h)
        self.h['1d']=aggregate(h['4h'],DAY)
        self.h['1w']=aggregate(h['4h'],WEEK,MONDAY_OFFSET)
        self.times={k:[b['t'] for b in v] for k,v in self.h.items()}
        self.cache={}
    def prefix(self,tf,t,n):
        j=bisect_right(self.times[tf],t-STEPS[tf])
        return self.h[tf][max(0,j-n):j]
    def between(self,tf,a,z):
        j=bisect_left(self.times[tf],a)
        k=bisect_right(self.times[tf],z-STEPS[tf])
        return self.h[tf][j:k]
    def zones(self,tf,t,d):
        at=t//STEPS[tf]*STEPS[tf]
        key=(tf,at,d)
        if key not in self.cache:
            self.cache[key]=prior_poi_zones(self.prefix(tf,t,100),STEPS[tf],t,d)
        return self.cache[key]
    def nearest(self,t,d,price,old_entry,old_shift):
        long=d=='long'
        out=[]
        for tf in ('1h','4h','1d'):
            for z in self.zones(tf,t,d):
                lo,hi=z['low'],z['high']; a=z['available_at']
                if not max(old_shift-86400,t-MAX_ZONE_AGE)<=a<=t:continue
                if not (old_entry<lo<hi<price if long else price<lo<hi<old_entry):continue
                seq=self.between('5m',a,t)
                # History must cover the entire zone lifespan, not just recent bars.
                if len(seq)!=(t-a)//300:continue
                if any(b['l']<=lo if long else b['h']>=hi for b in seq):continue
                # Already-reacted zone requires separate repeated-test logic.
                if any(b['l']<=hi if long else b['h']>=lo for b in seq):continue
                out.append(dict(z,tf=tf))
        return min(out,key=lambda z:(abs(price-(z['high'] if long else z['low'])),-STEPS[z['tf']],-z['available_at'])) if out else None
    def changed(self,t,d,since,tfs=('1w','1d','4h','1h')):
        # Only a newly closed opposing structural shift in the higher hierarchy.
        opposite='bearish_shift_candidate' if d=='long' else 'bullish_shift_candidate'
        for tf in tfs:
            seq=self.prefix(tf,t,100)
            if not seq:continue
            closed=seq[-1]['t']+STEPS[tf]
            if closed<=since:continue
            event= fresh_structure_break(seq,tf) if tf in ('1h','4h') else None
            if tf in ('1w','1d'):
                from src.structure import structural_shift
                event=structural_shift(seq)
            if event and event['kind']==opposite:return tf
        return None
    def info(self,t,d):
        out={}
        for tf in ('1w','1d','4h','1h','15m'):
            seq=self.prefix(tf,t,100)
            if len(seq)<2:continue
            p=confirmed_pivots(seq,STEPS[tf],d,t)
            # Swing liquidity proxy: strict unbreached since pivot. Equal-level
            # clusters require separate study. No order-book inference.
            key='h' if d=='long' else 'l'
            unswept=[v['level'] for v in p if not any((b[key]>=v['level'] if d=='long' else b[key]<=v['level']) for b in seq if b['t']>v['pivot_at'])]
            out[tf]=dict(inside_event=mother_event(*seq[-2:]),momentum=momentum(seq),unswept=unswept[-10:])
        return out
    def fta(self,t,d,e,target):
        frames={tf:self.prefix(tf,t,min(900,60*86400//step)) for tf,step in STEPS.items() if tf in ('15m','1h','4h','1d')}
        # Fine M15 history must span the lookback used by fta_context.
        frames['15m']=self.prefix('15m',t,60*96)
        z=fta_context(frames,STEPS,d,e,target,t)['opposing']
        if any(v and v['inside'] for v in z.values()):return None
        levels=[v['low' if d=='long' else 'high'] for v in z.values() if v]
        return min(levels+[target],key=lambda x:abs(x-e))

def replay_one(p,h,ctx,mode):
    preserve=mode.endswith('_preserve')
    mode=mode.removesuffix('_preserve')
    bars=h['5m'];times=ctx.times['5m'];t0=p['entry_close_utc']
    row=base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
             generated_at_utc=base.now_at(t0).isoformat(),decision=p['direction'].upper(),paper_signal=p),[],base.now_at(t0),enabled=True)
    if row is None:return None
    orig=dict(row);d=p['direction'];long=d=='long';s0=p['stop_loss'];tp=p['take_profit'];e0=p['entry']
    start=bisect_left(times,row['eligible_from'])
    zone=None;watch_at=None;touch=None;extreme=None;replacement=False;reasons=[];scheduled=None
    risk=abs(e0-s0)
    # Include the observed closed bar(s) between signal decision and activation.
    favorable=0
    for j in range(start,len(bars)):
        b=bars[j]; t=b['t']+300
        window=bars[max(0,j-359):j+1]
        # In preserve mode, process the existing limit through the close before
        # switching at a future eligible open. If filled intra-bar, abandon review.
        # At a scheduled market open, replace atomically before observing that bar.
        processed=False
        market_due=scheduled and not replacement and b['t']==scheduled['eligible_from']
        if preserve and zone and not replacement and row['status']=='pending' and not market_due:
            row=fixed(row,window)
            processed=True
            if row['status']=='open':
                zone=None;scheduled=None;touch=None;extreme=None
                continue
            if row['status']!='pending' and not str(row.get('cancel_reason','')).startswith('opposing_'):
                return row,t
        if market_due:
            # A market plan is only priced at its actual eligible bar OPEN.
            # The prior bar has already been processed without seeing this open.
            e=b['o']; stop=scheduled['stop']; decision=scheduled['decision']
            fta=ctx.fta(decision,d,e,tp)
            if not valid_geometry(d,e,stop,tp) or fta is None:
                if preserve and row['status']=='pending':
                    zone=None;scheduled=None;touch=None;extreme=None
                    row=fixed(row,window)
                    if row['status'] not in ('pending','open'):return row,t
                    continue
                return dict(orig,status='cancelled',cancel_reason='market_open_rejected_rr_or_fta',reasons=reasons),b['t']
            new=dict(p,entry=e,stop_loss=stop,take_profit=tp,fta=fta,fta_kind='recomputed',
                entry_close_utc=decision,shift_close_utc=decision,poi_available_at=zone['available_at'],
                episode_id=p['episode_id']+':replan',model='REPLAN_'+zone['tf']+'_'+scheduled['tf'],
                htf=zone['tf'],poi_kind=zone['kind'],poi_low=zone['low'],poi_high=zone['high'],poi_formed=zone['formed'])
            nr=base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
                generated_at_utc=base.now_at(decision).isoformat(),decision=d.upper(),paper_signal=new),[],base.now_at(decision),enabled=True)
            if not nr:return dict(orig,status='cancelled',cancel_reason='market_admission_rejected'),b['t']
            row=dict(nr,parent_id=orig['id'],replan_zone=zone,replan_at=watch_at,poi_touch=touch,
                     replan_context=ctx.info(decision,d),entry_route=mode,reasons=reasons,market_open_at=b['t'])
            replacement=True
        if zone and not replacement:
            # Old order was already cancelled. Never fill it during watch.
            global_change=ctx.changed(t,d,watch_at,('1w','1d','4h') if preserve else ('1w','1d','4h','1h'))
            thesis_end=(b['h']>=tp if long else b['l']<=tp) or (b['l']<=s0 if long else b['h']>=s0) or global_change
            zone_end=t-watch_at>MAX_WATCH or (b['c']<zone['low'] if long else b['c']>zone['high'])
            if thesis_end:
                return dict(orig,status='cancelled',cancel_reason='replan_watch_invalidated',reasons=reasons),t
            if zone_end:
                if preserve and row['status']=='pending':
                    zone=None;scheduled=None;touch=None;extreme=None
                    continue
                return dict(orig,status='cancelled',cancel_reason='replan_context_invalidated',reasons=reasons),t
            if b['l']<=zone['high'] and b['h']>=zone['low']:
                if touch is None:touch=t
            if touch is None:continue
            extreme=(min(extreme,b['l']) if long else max(extreme,b['h'])) if extreme is not None else (b['l'] if long else b['h'])
            tf='5m' if zone['tf']=='1h' else '15m'
            if scheduled or t<=touch or t%STEPS[tf]:continue
            ev=fresh_structure_break(ctx.prefix(tf,t,120),tf)
            if not ev or ev['kind']!=('bullish_shift_candidate' if long else 'bearish_shift_candidate'):continue
            # Require confirmed shift after POI touch, stop behind reaction extreme.
            stop=extreme*(.9997 if long else 1.0003)
            if mode=='market':
                # Schedule; no data from the future eligible open is consulted.
                scheduled=dict(stop=stop,decision=t,eligible_from=t+300,tf=tf)
                continue
            else:
                zz=ctx.zones(tf,t,d)
                zz=[z for z in zz if touch<=z['available_at']<=t and (stop<z['high']<b['c'] if long else b['c']<z['low']<stop)]
                if not zz:continue
                z=min(zz,key=lambda z:abs(b['c']-(z['high'] if long else z['low'])))
                e=z['high'] if long else z['low']
                if not valid_geometry(d,e,stop,tp):reasons.append('limit_rejected_rr');continue
            fta=ctx.fta(t,d,e,tp)
            if fta is None:reasons.append('rejected_inside_opposing_fta');continue
            new=dict(p,entry=e,stop_loss=stop,take_profit=tp,fta=fta,fta_kind='recomputed',
                entry_close_utc=t,shift_close_utc=t,poi_available_at=zone['available_at'],
                episode_id=p['episode_id']+':replan',model='REPLAN_'+zone['tf']+'_'+tf,
                htf=zone['tf'],poi_kind=zone['kind'],poi_low=zone['low'],poi_high=zone['high'],poi_formed=zone['formed'])
            nr=base.admit(dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
                generated_at_utc=base.now_at(t).isoformat(),decision=d.upper(),paper_signal=new),[],base.now_at(t),enabled=True)
            if nr is None:continue
            row=dict(nr,parent_id=orig['id'],replan_zone=zone,replan_at=watch_at,poi_touch=touch,
                     replan_context=ctx.info(t,d),entry_route=mode,reasons=reasons)
            replacement=True
            if mode=='market':row['market_open_at']=t+300
            continue
        if b['t']<row['eligible_from']:continue
        if replacement and mode=='market' and row['status']=='pending':
            # First eligible bar open execution. Never use close to choose open.
            assert b['t']==row['market_open_at']
            row.update(status='open',fill_bar=b['t'])
            # Same-bar stop/target ambiguity still handled by fixed.
        row=fixed(row,window if row['status']=='pending' else [b])
        if row['status'] not in ('pending','open'):
            # A cancellation on opposing local shift can still permit a
            # fresh same-side context review, but never a fill of the old order.
            if not (preserve and not replacement and str(row.get('cancel_reason','')).startswith('opposing_')):return row,t
        if row['status']=='open' or replacement:continue
        favorable=max(favorable,(b['h']-e0 if long else e0-b['l'])/risk)
        if favorable<MIN_MOVE_R or 'pre_entry_fta_bar' not in row:
            if row['status']=='cancelled':return row,t
            continue
        if ctx.changed(t,d,t0,('1w','1d','4h') if preserve else ('1w','1d','4h','1h')):
            return dict(row,status='cancelled',cancel_reason='higher_tf_shift_after_displacement'),t
        z=ctx.nearest(t,d,b['c'],e0,p['shift_close_utc'])
        if z:
            zone=z;watch_at=t;reasons.append('fta_and_displacement_reprice')
        elif row['status']=='cancelled':return row,t
    if zone and not replacement and not (preserve and row['status']=='pending'):
        return dict(orig,status='cancelled',cancel_reason='replan_watch_end_of_data',reasons=reasons),times[-1]+300
    return row,times[-1]+300

def metrics(rows):
    closed=[r for r in rows if r['status'] in ('win','loss','be')]
    eq=peak=1000.;dd=gain=loss=0
    for r in closed:
        pnl=r['pnl_usd'];eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
        gain+=max(0,pnl);loss+=max(0,-pnl)
    return dict(orders=len(rows),closed=len(closed),wins=sum(r['status']=='win' for r in closed),
        wr=100*sum(r['status']=='win' for r in closed)/len(closed) if closed else None,pnl=eq/10-100,
        pf=gain/loss if loss else None,dd=dd,statuses=dict(Counter(r['status'] for r in rows)),
        replacements=sum('parent_id' in r for r in rows),
        replacement_closed=sum('parent_id' in r for r in closed),
        replacement_R=sum(r['r_multiple'] for r in closed if 'parent_id' in r),
        cancellations=dict(Counter(r.get('cancel_reason') for r in rows if r['status']=='cancelled')))

def run(stream,h,mode):
    import study37
    ctx=Context(h)
    prior=study37.trial
    def trial(p,bars,times,cancel):return replay_one(p,h,ctx,mode)
    try:
        study37.trial=trial
        _,rows,blocked=portfolio(stream,h['5m'],ctx.times['5m'],{},True)
    finally:study37.trial=prior
    return metrics(rows),rows,blocked

def stream_from(path):
    path=Path(path)
    a=[dict(x['base'],group37='core_struct') for x in map(json.loads,(path/'scan30.jsonl').open())
       if x['base']['poi_kind']=='IFVG' or x['base']['model']=='SESSION_SWEEP_M15_SHIFT']
    a.extend(dict(p,group37='core_key') for p in map(json.loads,(path/'plans28.jsonl').open()) if p['origin_poi']['tf']=='KEY')
    return a

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--history',required=True);parser.add_argument('--manifest',required=True)
    parser.add_argument('--proposals',required=True);parser.add_argument('--archive',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    h=json.loads(Path(args.history).read_text());m=json.loads(Path(args.manifest).read_text())
    for tf,(_,step) in base.FRAMES.items():
        assert digest(h[tf])==m['history'][tf]['sha256'],tf
        base.validate_history(h[tf],h[tf][0]['t'],h[tf][-1]['t']+step,step)
    stream=stream_from(args.proposals)
    start=base.utc_date(m.get('start','2025-12-10'));end=base.utc_date(m.get('end_exclusive','2026-12-10'))
    stream=[p for p in stream if start<=p['entry_close_utc']<end]
    # Compare against full archived candidates; occupancy changes require all proposals.
    ref=json.loads(Path(args.archive).read_text())
    s,old,blocked=portfolio(stream,h['5m'],[b['t'] for b in h['5m']],{},True)
    assert [(r['id'],r['status']) for r in old]==[(r['id'],r['status']) for r in ref['rows']], (len(old),len(ref['rows']))
    ref_metrics=metrics(old);print('control',ref_metrics,flush=True)
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    summary={'control':ref_metrics}
    for mode in ('market','limit','market_preserve','limit_preserve'):
        result,rows,blocked=run(stream,h,mode)
        summary[mode]=result
        print(mode,result,flush=True)
        (out/(mode+'.json')).write_text(json.dumps(dict(rows=rows,blocked=blocked),allow_nan=False))
    (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))

if __name__=='__main__':main()
