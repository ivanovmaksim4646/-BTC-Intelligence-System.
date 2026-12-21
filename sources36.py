"""Only closed candles. Import after verified_history and rec28."""
from collections import defaultdict, Counter
from functools import lru_cache
import json
import plans28 as legacy
from levels36 import IndependentContextPolicy
from src import okx_tda20_recognition as rec, okx_tda_v19 as v19
from src.okx_m15_structural_gate import qm_shifts
from src.okx_fvg_width_research_v1 import allowed
from src.okx_tda22_reaction import reaction_status
from src.okx_tda25_replay import old

h, idx, base = legacy.h, legacy.idx, legacy.base
snapshot = legacy.tda.snapshot

def supplemental():
    """Retain concurrent POI and KEY origins through planning."""
    groups = defaultdict(list)
    with (rec.ROOT / 'events.jsonl').open() as f:
        for line in f:
            q = json.loads(line)
            if q['pivot_proxy'] == 'legacy_session':
                continue
            origins = [x['working_poi'] for x in old.tda.convert(q)]
            origins.extend(legacy.evidence(q))
            for z in origins:
                if z['tf']=='SESSION' or z['available_at'] > q['touch_at']:
                    continue
                if not allowed(z, rec.STEP.get(z['tf'])):
                    continue
                candidate = dict(q, working_poi=z)
                if z['tf']!='1d' and reaction_status(candidate,h['15m'],idx['15m'])=='earlier_deeper_extreme':
                    continue
                groups[q['shift_close']].append(candidate)
    for t, qs in sorted(groups.items()):
        for p in legacy.calc((t, qs)):
            z = p['origin_poi']
            if z['tf']=='KEY':
                label = 'MAJOR_SWEEP' if 'swing' in z['kind'] else 'KEY_SWEEP'
            else:
                label = z['tf']+'_'+z['kind']
            yield dict(p,model=label+'_SHIFT_M15')

@lru_cache(maxsize=256)
def daily_zones(day,d):
    return rec.zones(snapshot('1d',day),'1d',day,d)

def daily_hits(q,step):
    touch, at, d = q['touch_at'], q['shift_close'], q['direction']
    for z in daily_zones(touch//86400*86400,d):
        if not z['low']<=q['extreme']<=z['high']:
            continue
        if not v19.active(z,snapshot('1d',at),86400,at):
            continue
        if z['kind']=='OB' and not v19.qualified_ob(z,snapshot('1d',touch),86400):
            continue
        # Require the first visit. Use full M15 history for intraday fills.
        a = z['available_at']
        rows = snapshot('15m',at,(at-a)//900)
        if not rows or rows[0]['t']!=a or any(rec.overlap(x,z) for x in rows if x['t']<touch):
            continue
        if z['kind'] in ('FVG','IFVG') and any(rec.full(x,z) for x in rows):
            continue
        yield dict(z,state='active')

def htf_events(at,frames):
    m = frames['15m']['bars']
    for x in qm_shifts(m):
        if x['shift_close']==at:
            yield '15m',dict(direction=x['direction'],shift_close=at,touch_at=x['head_open'],
                extreme=x['head'],swing_level=x['neckline'],shift_price=m[-1]['c'])
    for tf in ('1h','4h'):
        step = rec.STEP[tf]
        if at%step:
            continue
        rows = frames[tf]['bars']
        for d in ('long','short'):
            for i in range(len(rows)-2,max(4,len(rows)-14),-1):
                q = v19.local_shift(rows,step,i,d)
                if q and q['shift_close']==at:
                    yield tf,q

def level_plans(q,frames,at,policy):
    ctx=policy.context(dict(q,head_open=q['touch_at']))
    if not ctx:
        return
    for item in ctx['evidence']+ctx.get('key_level_reactions',[]):
        level=item['level']
        z=dict(kind=item['type'],tf='KEY',low=level,high=level,direction=q['direction'],
               available_at=item.get('available_at',item.get('confirmed_at')))
        label='KEY_REACTION' if item['type']=='key_level_reaction' else 'MAJOR_SWEEP'
        for p in old.tda.plans(frames,[dict(q,working_poi=z)],at,'retest',Counter()):
            yield dict(p,model=label+'_QM_M15',level_evidence=item)

def higher():
    policy=IndependentContextPolicy(legacy.tda.bars)
    for at in range(legacy.start+900,legacy.end,900):
        frames = base.snapshot_at(h,idx,at)['timeframes']
        for tf,q in htf_events(at,frames):
            if tf=="15m":
                yield from level_plans(q,frames,at,policy)
            for z in daily_hits(q,rec.STEP[tf]):
                label = 'D1_QM_M15' if tf=='15m' else 'D1_SHIFT_'+tf
                for p in old.tda.plans(frames,[dict(q,working_poi=z)],at,'retest',Counter()):
                    yield dict(p,model=label,shift_tf=tf,extreme_open=q['touch_at'])

if __name__=='__main__':
    with open('sources36.jsonl','w') as f:
        for source in (supplemental,higher):
            for p in source():
                print(json.dumps(p,allow_nan=False),file=f)

