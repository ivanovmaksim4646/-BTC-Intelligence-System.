"""Offline diagnostic sidecar. No order placement, sends or live state."""
from collections import defaultdict
from copy import deepcopy
from math import isfinite
from modules38 import REGISTRY
from study37 import base, fixed, head, priority
from study36 import admit
from src.okx_outcome_tracker_v1 import check_bar


def matches(k, p):
    if k not in REGISTRY:
        return False
    if k == 'core37':
        if p.get('group37') == 'core_key':
            return p.get('origin_poi', {}).get('tf')=='KEY' and p['model']=='TDA28'
        return p.get('group37')=='core_struct' and (p['model']=='SESSION_SWEEP_M15_SHIFT'
            or (p['model']=='MTF_POI_QM_M15' and p['poi_kind']=='IFVG'))
    if k in ('solo_ranges28','solo_ranges32'):
        origins=('dev28',) if k=='solo_ranges28' else ('dev30','devW')
        return p.get('group37') in origins and p['model'].startswith('EDGE_') and 'range_bounds' in p
    return p['model']==p.get('group37')==k[5:]


def proposal(module,p,t):
    """Only time-t inputs. No future outcome fields are trusted."""
    try:
        if not matches(module,p) or p['entry_close_utc']!=t or not p.get('episode_id'):
            return None
        if any(f in p for f in ('r_multiple','exit_price','closed_at','fill_bar','pnl_usd')):
            return None
        if not (0<=t-p['shift_close_utc']<1800 and p['shift_close_utc']%900==0):
            return None
        if p.get('management')!='fta_or_ltf_shift_be_v1':
            return None
        if any(not isfinite(p[f]) for f in ('entry','take_profit','stop_loss','fta')):
            return None
        return admit(p)
    except (KeyError,TypeError,ValueError,ArithmeticError):
        return None


class ShadowBook:
    """One position and account per module. Send complete closed M5 batches in order."""
    def __init__(self):
        self.bars=[]
        self.rows={k:[] for k in REGISTRY}
        self.taken=defaultdict(set)
        self.seen=defaultdict(set)
        self.rejections=[]
        self.clock=None

    def close(self,venue,b,proposals):
        if venue!=base.VENUE or not check_bar(b) or (self.clock is not None and b['t']!=self.clock):
            raise ValueError('wrong venue, stale, gap or invalid M5')
        if any(k not in self.rows for k in proposals):
            raise ValueError('unknown module')
        self.clock=t=b['t']+300
        self.bars=(self.bars+[dict(b)])[-360:]
        events=defaultdict(list)
        for k,log in self.rows.items():
            if log and log[-1]['status'] in ('open','pending') and b['t']>=log[-1]['eligible_from']:
                log[-1]=fixed(log[-1],self.bars)
            if not proposals.get(k):
                continue
            if log and log[-1]['status'] in ('open','pending'):
                self.rejections.append((t,k,'busy'))
                continue
            valid=[]
            for p in proposals[k]:
                r=proposal(k,p,t)
                if r is None:
                    self.rejections.append((t,k,'invalid'))
                elif r['episode_id'] in self.seen[k] or (p['group37']!='core_struct' and head(p) in self.taken[k]):
                    self.rejections.append((t,k,'repeat'))
                else:
                    valid.append((p,r))
            if not valid:
                continue
            if len({r['direction'] for p,r in valid})>1:
                self.rejections.append((t,k,'opposing'))
                continue
            p,r=min(valid,key=lambda pair:(pair[0]['group37']!='core_struct',priority(pair[0])))
            equity=base.stats(log)['equity_usd']
            if equity<=0:
                self.rejections.append((t,k,'capital'))
                continue
            for f in ('quantity_btc','risk_usd'):
                r[f]*=equity/1000
            self.seen[k].add(r['episode_id'])
            if p['group37']!='core_struct':
                self.taken[k].add(head(p))
            log.append(dict(r,plan=deepcopy(p)))
            key=tuple(r[f] for f in ('direction','entry','stop_loss','take_profit'))
            events[key].append(k)
        kind='empty'
        if events:
            kind='opposing' if len({x[0] for x in events})>1 else 'alternatives' if len(events)>1 else 'single_plan'
        return dict(decision=t,venue=venue,classification=kind,execution_enabled=False,
                    telegram_enabled=False,plans=[dict(direction=d,entry=e,stop=s,target=tp,
                    modules=mods) for (d,e,s,tp),mods in events.items()])
