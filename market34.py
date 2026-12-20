"""Research-only alternative: market after already confirmed deviation Shift.
No exchange orders, no production mutations. Identical limit control retained.
"""
from src.okx_structural_risk_v3 import plan
from src.okx_deviation_case_replay import fta_context
from src.okx_deviation_entry_audit import STEPS, WATCH

def propose(event, context, m):
    b,e,q=event['bounds'],event['episode'],event['shift']
    at=event['at']; d=e['direction']; long=d=='long'
    route=event['route']['route']
    lo,hi=b['low'],b['high']; target=hi if long else lo
    price=q['shift_price']
    if not b['confirmed_at']<=e['sweep_open']<=e['extreme_open']<q['shift_close']==at:
        return None,'chronology'
    if q['direction']!=d or not (e['extreme']<lo if long else e['extreme']>hi):
        return None,'invalid_deviation'
    if route==WATCH:
        if e['reclaim_close'] is None or not e['extreme_open']<e['reclaim_close']<=at:
            return None,'missing_reclaim'
    elif route=='AGGRESSIVE_POI_PROXY':
        if not event['external_poi_candidates'] or e['reclaim_close'] is not None:
            return None,'missing_external_poi'
    else:return None,'unknown_route'
    seq=[x for x in m if e['sweep_open']<=x['t'] and x['t']+900<=at]
    if [x['t'] for x in seq]!=list(range(e['sweep_open'],at,900)):
        return None,'gap'
    if any((x['h']>=target if long else x['l']<=target) for x in seq):
        return None,'target_already_hit'
    if any((x['l']<e['extreme'] if long else x['h']>e['extreme']) for x in seq):
        return None,'extreme_invalidated'
    r=plan(d,price,e['extreme'],[],[target],cost_bps=14,buffer_bps=3)
    if r['status']!='paper_candidate':
        return None,r['reason']
    if not geometry_ok(d,lo,hi,price,r['stop_loss'],target,route):
        return None,'wrong_edge'
    f=fta_context(context,STEPS,d,price,target,at)
    if any(z and z['inside'] for z in f['opposing'].values()):
        return None,'shift_inside_fta'
    levels=[z['low' if long else 'high'] for z in f['opposing'].values() if z]
    fta=min(levels+[target],key=lambda v:abs(v-price))
    if not (price<fta<=target if long else target<=fta<price):
        return None,'fta_geometry'
    return dict(direction=d,entry=price,stop_loss=r['stop_loss'],take_profit=target,
        cost_bps=14,entry_close_utc=at,paper_only=True,episode_id=f'{d}:m15:{at}',
        model='EDGE_MARKET_'+route,shift_close_utc=at,htf=q['tf'],
        poi_kind='MARKET_SHIFT',poi_available_at=at,management='fta_or_ltf_shift_be_v1',
        fta=fta,fta_kind='research_proxy',range_method=b['method'],
        range_tf=event['range_tf'],range_bounds=[lo,hi],extreme_open=e['extreme_open'],
        shift_tf=q['tf'],planned_rr_net=r['rr_net_estimate'],market_route=route,
        entry_mode='market_next_m5_open',sweep_open=e['sweep_open'],
        reclaim_close=e['reclaim_close'],sweep_extreme=e['extreme'],
        range_confirmed_at=b['confirmed_at']), 'ok'

def geometry_ok(d,lo,hi,entry,stop,tp,route):
    if not 0<lo<hi or d not in ('long','short') or route not in (WATCH,'AGGRESSIVE_POI_PROXY'):return False
    long=d=='long'
    if tp!=(hi if long else lo):return False
    if not (0<stop<entry<tp if long else stop>entry>tp):return False
    mid=(lo+hi)/2
    if route==WATCH:return lo<entry<mid if long else mid<entry<hi
    return entry<lo if long else entry>hi

def executable(p,prior,bar):
    """At the first legal M5 open; use only the completed latency bar and open price."""
    at=p['entry_close_utc']; d=p['direction']; long=d=='long'
    if prior['t']!=at or bar['t']!=at+300:return None,'gap'
    e,s,t=bar['o'],p['stop_loss'],p['take_profit']
    # Stop/target consumed before first executable price => no order.
    if (prior['l']<=s or prior['h']>=t) if long else (prior['h']>=s or prior['l']<=t):
        return None,'invalidated_during_latency'
    if not geometry_ok(d,*p['range_bounds'],e,s,t,p['market_route']):
        return None,'wrong_edge_at_open'
    if not (e<p['fta'] if long else e>p['fta']):
        return None,'fta_at_open'
    fee=e*p['cost_bps']/10000
    rr=(abs(t-e)-fee)/(abs(e-s)+fee)
    if rr<2:return None,'net_rr_at_open'
    return dict(p,entry=e,planned_rr_net=rr),'ok'
