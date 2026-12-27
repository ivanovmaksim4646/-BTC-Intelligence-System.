"""Research context. A missed edge does not retire or redraw the range.
Keep near-zone reactions distinct from sweeps. Never issue orders here.
"""
from src.okx_m15_structural_gate import ob_zones
from src.binance_poi_qm_v1 import fvg_zones

def zones(frames,b,until):
    mid=(b['low']+b['high'])/2
    for tf,step in [('1h',3600),('4h',14400),('1d',86400)]:
        rows=[x for x in frames[tf] if b['confirmed_at']-60*86400<=x['t'] and x['t']+step<=until]
        for i,x in enumerate(rows):
            at=x['t']+step
            if i<2 or at>=until:continue
            chunk=rows[max(0,i-3):i+1]
            if any(y['t']-v['t']!=step for v,y in zip(chunk,chunk[1:])):continue
            candidates=[dict(z,kind='FVG',available_at=at) for z in fvg_zones(chunk[-3:])]
            for side in ('long','short'):
                candidates.extend(ob_zones(chunk,step,at,side))
            for z in candidates:
                lo,hi=z['low'],z['high']
                if hi<=lo or (tf=='1h' and z['kind']=='FVG' and hi-lo<100):continue
                up=z['direction']=='long'
                if not (b['low']<hi<mid if up else mid<lo<b['high']):continue
                gap=max(0,lo-b['low'] if up else b['high']-hi)
                # The one-width band is an exploratory label only.
                if gap>hi-lo:continue
                invalid=next((v['t']+step for v in rows[i+1:] if (v['c']<lo if up else v['c']>hi)),None)
                yield dict(z,tf=tf,gap=gap,invalid=invalid)

def observe5(b,step,bars,until,pois):
    first=b['first_opposite']+step
    wanted='short' if b['impulse_direction']=='long' else 'long'
    result=dict(events=[],status='observing',order_allowed=False,expected=wanted)
    pos=first
    pending=[]
    for v in bars:
        t=v['t']
        if t<first or t+300>until:continue
        if t!=pos:
            result['status']='history_gap'
            return result
        pos+=300
        low,high=v['l']<=b['low'],v['h']>=b['high']
        if low and high:
            result['status']='ambiguous'
            return result
        side=result['expected']
        up=side=='long'
        if low or high:
            actual='long' if low else 'short'
            pending=[]
            if actual!=side:
                if result['events']:
                    last=result['events'][-1]
                    swept=low and v['l']<b['low'] or high and v['h']>b['high']
                    if swept and last['kind']!='sweep':last.setdefault('later_sweep',pos)
                continue
            kind='sweep' if (v['l']<b['low'] if up else v['h']>b['high']) else 'touch'
            event=dict(kind=kind,side=side,at=pos)
        else:
            if t<b['confirmed_at']:continue
            pending=[z for z in pending if not z.get('invalid') or z['invalid']>pos]
            for z in pois:
                if z['direction']!=side or z['available_at']>t or (z.get('invalid') and z['invalid']<=pos):continue
                if v['l']<=z['high'] and v['h']>=z['low'] and z not in pending:pending.append(z)
            reactions=[z for z in pending if (v['c']>z['high'] if up else v['c']<z['low'])]
            if not reactions:continue
            z=min(reactions,key=lambda z:z['gap'])
            event=dict(kind='near_poi',side=side,at=pos,tf=z['tf'],poi=z['kind'],gap=z['gap'],low=z['low'],high=z['high'])
            pending=[]
        result['events'].append(event)
        result['expected']='short' if up else 'long'
    if pos!=until//300*300:result['status']='history_gap'
    return result

