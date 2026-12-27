"""Two user-derived refinements; no threshold search or production changes."""
import json
from pathlib import Path
from collections import Counter
from expansion37 import Scanner
from replan39 import stream_from,STEPS,rr
from study37 import portfolio
from context39 import principal
from src.impulse_extreme_replay import filtered
from src.range_visits import observe,zones as range_zones

def near_range_candidates(scanner,extra,output=Path('expansion37-results')):
    ctx=scanner.ctx;cache={};out=[];counts=Counter()
    for p in extra:
        if p['model']!='M5_QM_HTF_POI':continue
        counts['HTF_POI_proposals']+=1
        d=p['direction'];long=d=='long';t=p['qm_head'];z=p['origin_poi']
        headbar=ctx.between('5m',t,t+300)[0];head=headbar['l' if long else 'h']
        shift=p['shift_close_utc'];last=ctx.prefix('5m',shift,1)[-1]['c'];e=p['entry']
        # The confirmed LTF reaction must have moved away from the working POI.
        if not (last>z['high'] if long else last<z['low']):
            counts['no_proximal_reaction']+=1;continue
        for tf in ('1d','4h','1h'):
            step=STEPS[tf];at=t//step*step;k=(tf,at)
            if k not in cache:
                seq=ctx.prefix(tf,t,100);cache[k]=principal(filtered(seq,step,t),seq)[0]
            b=cache[k]
            if not b or b['confirmed_at']>t:
                counts['no_unique_confirmed_parent']+=1;continue
            lo,hi=b['low'],b['high'];mid=(lo+hi)/2
            # Existing near-edge POI convention: gap <= the zone width.
            if long:
                if not(lo<=z['low']<=head<=z['high']<mid and z['low']-lo<=z['high']-z['low'] and lo<=e<mid):
                    counts['not_near_expected_edge_geometry']+=1;continue
            else:
                if not(mid<z['low']<=head<=z['high']<=hi and hi-z['high']<=z['high']-z['low'] and mid<e<=hi):
                    counts['not_near_expected_edge_geometry']+=1;continue
            first=b['first_opposite']+step;until=t//900*900
            bars=ctx.between('15m',first,until)
            if not bars or len(bars)!=(until-first)//900:
                counts['incomplete_rotation_history']+=1;continue
            # Reuse the existing alternating near-POI observer. All zones,
            # touches, reactions and invalidations are bounded by "until".
            rk=(lo,hi,b['confirmed_at'],until)
            if rk not in cache:
                frames={name:ctx.prefix(name,until,120*86400//STEPS[name]) for name in ('1h','4h','1d')}
                pois=list(range_zones(frames,b,until))
                cache[rk]=observe(b,step,bars,until,pois)
            rot=cache[rk]
            if rot['status']!='observing' or rot['expected']!=d:
                counts['wrong_rotation']+=1;continue
            tp=hi if long else lo;s=p['stop_loss'];net=rr(e,s,tp)
            if net<2:
                counts['net_rr_below_two']+=1;continue
            if any(x['h']>=tp if long else x['l']<=tp for x in ctx.between('5m',t,p['entry_close_utc'])):continue
            new=dict(p,model='M5_QM_NEAR_RANGE',group37='M5_QM_NEAR_RANGE',take_profit=tp,target_kind='RANGE_opposite_edge',rr_net_estimate=net,
                     range_context=dict(tf=tf,low=lo,high=hi,formed=b['confirmed_at'],role='near_POI',previous_visits=rot['events']))
            if abs(new['fta']-e)>abs(tp-e):new.update(fta=tp,fta_kind='opposite_edge',fta_zone=None)
            out.append(new);counts[tf]+=1;break
    print('near range',counts,flush=True)
    (output/'near-range-counts.json').write_text(json.dumps(counts,indent=2))
    return out

if __name__=='__main__':
    import sys
    hist,prop,output=sys.argv[1:]
    output=Path(output)
    h=json.loads(Path(hist).read_text());core=stream_from(prop)
    extra=json.loads((output/'proposals.json').read_text())
    near=near_range_candidates(Scanner(h),extra,output)
    closefta=[p for p in extra if p['model']=='M5_QM_HTF_POI' and abs(p['fta']-p['entry'])<=.5*abs(p['entry']-p['stop_loss'])]
    bars=h['5m'];times=[b['t'] for b in bars];cache={};out={}
    for role,stream in [('M5_near_FTA',closefta),('near_range',near)]:
        print(role,'proposals',len(stream),'episodes',len({p['episode_id'] for p in stream}),flush=True)
        for key,a in [('solo',stream),('paired',core+stream)]:
            s,rows,_=portfolio(a,bars,times,cache)
            out[role+'_'+key]=s
            print(key,s,flush=True)
    (output/'refine.json').write_text(json.dumps(out,indent=2))
    (output/'near-range-proposals.json').write_text(json.dumps(near))
