"""Deviation only, with #26 infrastructure. Research only."""
from src.alternating_edge import sequence
import json,sys
from collections import Counter,defaultdict
from bisect import bisect_right
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_deviation_case_replay as det
from src.okx_deviation_entry_audit import assess_zone,apply_fta,STEPS,WATCH
from src.okx_m15_structural_gate import ob_zones
from src.okx_entry_evidence_gate_v1 import prior_poi_zones
from src.tda26 import shifts,daily,replay
from src.deviation_regime import choose,phase
from src.okx_deviation_episode_research import episodes


def range_check(b,rows,step,sweep):
    """Research proxies only, frozen before the current excursion."""
    lo,hi=b['low'],b['high']
    if lo>=hi or b['confirmed_at']>sweep:return 'unconfirmed'
    start=b['first_opposite']
    seq=[x for x in rows if start<=x['t'] and x['t']+step<=sweep]
    if not seq or [x['t'] for x in seq]!=list(range(start,start + (sweep-start)//step*step,step)):
        return 'missing_history'
    sides=set()
    last=0
    for x in seq:
        # A wick or re-entry is not acceptance beyond a boundary.
        side=1 if x['l']>hi else -1 if x['h']<lo else 0
        if side and side==last:return 'accepted_outside'
        last=side
        if lo<=x['c']<=hi:
            sides.add((x['c']>b['mid'])-(x['c']<b['mid']))
    if not {-1,1}<=sides:return 'two_sided_balance_unproven'
    return 'ok'

def nested_range(box, candidates, rows, step, sweep):
    """Only enclosing, balanced ranges already valid before this sweep count."""
    lo, hi = box['low'], box['high']
    for parent in candidates:
        left, right = parent['low'], parent['high']
        if left <= lo and hi <= right and (left < lo or hi < right):
            if range_check(parent, rows, step, sweep) == 'ok':
                return True
    return False


def geometry(side,lo,hi,entry,stop,tp,aggressive):
    if not 0<lo<hi or side not in ('long','short'):return None
    long=side=='long'
    if tp!=(hi if long else lo):return None
    if not (0<stop<entry<tp if long else stop>entry>tp):return None
    mid=(lo+hi)/2
    if aggressive:
        if not (entry<lo if long else entry>hi):return None
    elif not (lo<entry<mid if long else mid<entry<hi):return None
    gross=abs(tp-entry)/abs(entry-stop)
    return dict(planned_rr_gross=gross,typical_rr=3<=gross<=10)

def select(options):
    # All candidates have passed the same pre-sweep test. Rank within route.
    # 'reclaimed' is a comparison key only; outside stays aggressive.
    return choose([(r,'reclaimed' if st=='outside' else st) for r,st in options])

from weekly30 import Weekly,W
weekly="--weekly" in sys.argv
def generate(history,start,end, *, audit_h4=False):
    from market34 import propose
    market=defaultdict(list);mc=Counter()
    parents_before = {}
    if weekly: wk=Weekly(history)
    frames={k:history[k] for k in ('15m','1h','4h')}
    frames['1d']=[b for b in daily(frames['4h'])]
    times=base.indexes(frames)
    def prefix(tf,at,n):
        j=bisect_right(times[tf],at-STEPS[tf])
        return frames[tf][max(0,j-n):j]
    out=defaultdict(list);counts=Counter();cache={}
    for tf in ('15m','1h'):
        step=STEPS[tf]
        for q in shifts(frames[tf],step):
            at=q['shift_close']
            if not start<=at<end:continue
            counts['qm_'+tf]+=1
            if counts['qm_'+tf]%200==0:print(tf,at,len(out),flush=True)
            d=q['direction'];long=d=='long';seq=prefix(tf,at,299)
            zones=[z for p in (prior_poi_zones,ob_zones) for z in p(seq,step,at,d)
                   if q['head_open']<z['available_at']<=at and (z['kind']=='IFVG' or z['available_at']==at)]
            if not zones:
                counts["no_entry_zone"]+=1
            m=prefix('15m',at,96*60)
            heads=[x for x in m if q['head_open']<=x['t']<q['head_open']+step and x['l' if long else 'h']==q['head']]
            if len(heads)!=1:
                counts["ambiguous_head"]+=1
                continue
            t=heads[0]['t']
            shift=dict(tf=tf,direction=d,shift_close=at,shift_price=seq[-1]['c'])
            context={k:prefix(k,at,60*86400//v) for k,v in STEPS.items()}
            if weekly:
                snapshot=wk.context(t)
                if not snapshot or not snapshot["ranges"]:continue
                context["1w"]=[v for v in wk.rows if v["t"]+W<=at]
                m=prefix("15m",at,len(frames["15m"]))
            for rt in ("1w",) if weekly else (('1h','4h','1d') if tf=='15m' else ('4h','1d')):
                size=W if weekly else STEPS[rt];key=(rt,(t-345600)//W if weekly else t//size)
                if weekly:cache[key]=snapshot["ranges"]
                if key not in cache:
                    history_tf=prefix(rt,t,299 if rt=="1h" else 60*86400//size)
                    cache[key]=filtered(history_tf,size,t)
                group=[];outside=[]
                for b in cache[key]:
                    if not (q['head']<b['low'] if long else q['head']>b['high']):continue
                    if b['confirmed_at']<m[0]['t']:continue
                    e=episodes(b,m,900,at)['current']
                    if not e or e['extreme_open']!=t or e['direction']!=d:
                        counts['different_episode']+=1
                        continue
                    state=phase(b,d,m,t,at)
                    if state not in ('outside','held','reclaimed'):continue
                    order=adaptive(b,size,m,e['sweep_open'],d)
                    if order!='ok':
                        counts['sequence_'+order]+=1
                        continue
                    reason=range_check(b,context[rt],size,e['sweep_open'])
                    if reason!='ok':
                        counts[reason]+=1
                        continue
                    sweep = e['sweep_open']
                    offset = 345600 if rt == '1w' else 0
                    closed = (sweep-offset)//size*size + offset
                    parent_key = (rt, closed)
                    if parent_key not in parents_before:
                        if rt == '1w':
                            prior_rows = wk.rows[:bisect_right(wk.ends, closed)]
                            candidates = (wk.context(closed) or {}).get('ranges', [])
                        else:
                            prior_rows = prefix(rt, closed, 299 if rt == '1h' else 60*86400//size)
                            candidates = filtered(prior_rows, size, closed)
                        parents_before[parent_key] = prior_rows, candidates
                    prior_rows, candidates = parents_before[parent_key]
                    if nested_range(b, candidates, prior_rows, size, sweep):
                        counts['nested_' + rt + '_suppressed'] += 1
                        continue
                    if state=='outside':
                        mh=det.midpoint_history(context[rt],size,b,e['sweep_open'])
                        outside.append((dict(bounds=b,episode=e,midpoint_history=mh),state))
                    if state in ('reclaimed','held'):
                        mh=det.midpoint_history(context[rt],size,b,e['sweep_open'])
                        group.append((dict(bounds=b,episode=e,midpoint_history=mh),state))
                if audit_h4 and rt != '4h':continue
                pool=group or outside
                status,chosen=select(pool)
                counts[status]+=1
                if not chosen:continue
                rec=next(x for x,_ in pool if (x['bounds']['low'],x['bounds']['high'])==chosen)
                b,e=rec['bounds'],rec['episode']
                external=[]
                route=WATCH
                if not group:
                    external=det.external_poi_evidence(context,STEPS,b,e)
                    if not external:
                        counts["missing_external"]+=1
                        continue
                    route='AGGRESSIVE_POI_PROXY'
                event=dict(at=at,range_tf=rt,bounds=b,episode=e,shift=shift,route=dict(route=route),external_poi_candidates=external)
                p,reason=propose(event,context,m)
                mc[reason]+=1
                if p:
                    p["has_limit_zone"]=bool(zones)
                    market[at].append(p)
                for z in zones:
                    a=assess_zone(event,z,m,btc=True)
                    if a.get('geometry_status') not in ('watch_only','candidate_geometry_only'):
                        counts.update(a['reasons']);continue
                    target=a['target_boundary_hypothesis'];entry=a['entry']
                    plan=geometry(d,b['low'],b['high'],entry,a['stop'],target,route!=WATCH)
                    if not plan:
                        counts['wrong_edge_or_target']+=1
                        continue
                    if any((x['h']>=target if long else x['l']<=target) for x in m if x['t']>=e['sweep_open']):
                        counts['edge_already_hit']+=1;continue
                    if not (entry<shift['shift_price']<target if long else target<shift['shift_price']<entry):continue
                    fl=det.fta_context(context,STEPS,d,entry,target,at)
                    fs=det.fta_context(context,STEPS,d,shift['shift_price'],target,at)
                    a['blocking_fta_observed']=any(x and x['inside'] for x in fl['opposing'].values())
                    apply_fta(a,fs)
                    if a['reasons']:counts.update(a['reasons']);continue
                    levels=[x['low' if long else 'high'] for x in fl['opposing'].values() if x]
                    fta=min(levels+[target],key=lambda v:abs(v-entry))
                    counts["plans_"+rt]+=1
                    out[at].append(dict(direction=d,entry=entry,stop_loss=a['stop'],take_profit=target,cost_bps=14,
                        entry_close_utc=at,paper_only=True,episode_id=f'{d}:m15:{at}',model='EDGE_'+route,
                        shift_close_utc=at,htf=tf,poi_kind=z['kind'],poi_available_at=z['available_at'],
                        management='fta_or_ltf_shift_be_v1',fta=fta,fta_kind='research_proxy',
                        range_method=b['method'],planned_rr_net=a['rr_net_to_boundary'],**plan,
                        range_tf=rt,range_bounds=a['range'],extreme_open=t,shift_tf=tf))
    return out,counts,market,mc


from src.impulse_extreme_replay import *
from src.range_visits import observe,zones
from functools import lru_cache
from collections import Counter
import bisect
h=json.loads(Path('history26.json').read_text())
from src.tda26 import daily
frames=dict(h,**{'1d':list(daily(h['4h']))})
ts={k:[x['t'] for x in v] for k,v in frames.items()}
@lru_cache(maxsize=2500)
def prior(lo,hi,confirm,until):
    ctx={k:frames[k][bisect.bisect_left(ts[k],confirm-60*86400):bisect.bisect_left(ts[k],until)] for k in ('1h','4h','1d')}
    return list(zones(ctx,dict(low=lo,high=hi,confirmed_at=confirm),until))
original=sequence
def adaptive(b,step,m,sweep,d):
    status=original(b,step,m,sweep,d)
    if not status.startswith('wait_'):return status
    context=observe(b,step,m,sweep,prior(b['low'],b['high'],b['confirmed_at'],sweep))
    if context['status']=='observing' and context['expected']==d:return 'ok'
    return status
start,end=map(base.utc_date,(base.START,base.END))
if __name__=="__main__":
    ev,counts,market,mc=generate(h,start,end)
    Path("devW.json" if weekly else "dev30.json").write_text(json.dumps(ev))
    Path("countsW.json" if weekly else "counts30.json").write_text(json.dumps(counts,indent=2))
    Path("marketW.json" if weekly else "market34.json").write_text(json.dumps(market))
    Path("marketCountsW.json" if weekly else "marketCounts34.json").write_text(json.dumps(mc,indent=2))
    print(len(ev),counts,len(market),mc,flush=True)

