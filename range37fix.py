"""Research only. Derive rotation before looking for an entry imbalance."""
from expansion37 import *
from visits37fix import observe5,zones
from replan39 import STEPS
from collections import defaultdict
def detect(s,q):
    c=s.ctx;t=q['head_open'];at=q['shift_close'];d=q['direction'];up=d=='long'
    price=c.prefix('5m',at,1)[-1]['c']
    for tf in ('1d','4h','1h'):
        step=STEPS[tf];k=('parent',tf,t//step)
        if k not in s.memo:
            seq=c.prefix(tf,t,100)
            s.memo[k]=principal(filtered(seq,step,t),seq)[0]
        b=s.memo[k]
        if not b or b['confirmed_at']>t:continue
        lo,hi=b['low'],b['high'];mid=(lo+hi)/2
        if not (lo<price<mid if up else mid<price<hi):continue
        start=b['first_opposite']+step
        if start>=t or start<c.times['5m'][0]:continue
        # Independently derive active edge POIs, including OB and FVG.
        key=('poi',tf,lo,hi,b['confirmed_at'],at//3600)
        if key not in s.memo:
            frames={f:c.between(f,b['confirmed_at']-60*86400,at) for f in ('1h','4h','1d')}
            s.memo[key]=list(zones(frames,b,at//3600*3600+1))
        z=s.memo[key]
        if not (q['head']<=lo if up else q['head']>=hi) and not any(x['direction']==d and x['available_at']<=t and (not x['invalid'] or x['invalid']>at) and x['low']<=q['head']<=x['high'] for x in z):continue
        # History ends before the QM head. A later fresh shift requires a new
        # alternating visit. No second trade for a repeated same-side shift.
        bars=c.between('5m',start,at)
        rot=observe5(b,step,bars,at,z)
        if rot['status']!='observing' or not rot['events']:continue
        ev=rot['events'][-1]
        if ev['side']!=d or ev['at']<=max(t,b['confirmed_at']):continue
        if ev['kind']=='near_poi' and not (ev['low']<=q['head']<=ev['high']):continue
        if ev['kind']!='near_poi' and not (q['head']<=lo if up else q['head']>=hi):continue
        return dict(tf=tf,low=lo,high=hi,formed=b['confirmed_at'],role='RANGE',event=ev,previous=rot['events'][-2:-1],A=b['impulse_end'],B=b['first_opposite'])
def main():
    h=json.load(open('../run26/history26.json'));s=Scanner(h);start=base.utc_date(base.START);end=base.utc_date(base.END)
    found=[];extra=[];seen=set()
    for q in qm_events(h['5m']):
        t=q['shift_close']
        if not start<=t<end:continue
        b=detect(s,q)
        if not b:continue
        found.append(dict(q=q,b=b))
        ident=(b['tf'],b['low'],b['high'],b['event']['at'],q['direction'])
        if ident in seen:continue
        for at in (t,t+300,t+600):
            if at>=end:break
            ps=s.plan_candidates(q,[],{'RANGE':b},at)
            if ps:
                extra+=ps;seen.add(ident);break
    print('events',len(found),Counter(x['b']['event']['kind'] for x in found),'plans',len(extra),flush=True)
    Path('range37events.json').write_text(json.dumps(found))
    cache={};bars=h['5m'];times=[b['t'] for b in bars]
    for name,stream in [('solo',extra),('combined',stream_from('primary')+extra)]:
        stats,rows,_=portfolio(stream,bars,times,cache)
        print(name,stats,flush=True)
        Path('range37'+name+'.json').write_text(json.dumps(dict(stats=stats,rows=rows)))
if __name__=='__main__':main()
