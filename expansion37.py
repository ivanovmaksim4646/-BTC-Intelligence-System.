"""One causal research extension: M5 QM after HTF POI / alternating range / IB sweep.
Frozen #37 portfolio and cost/stop management. No production imports for execution.
"""
from bisect import bisect_left
from collections import Counter
from pathlib import Path
import json
from replan39 import Context,STEPS,stream_from,rr
from study37 import base, portfolio, digest
from src.okx_fvg_width_research_v1 import prior_poi_zones
from src.okx_m15_structural_gate import qm_shifts
from src.okx_entry_evidence_gate_v1 import structural_plan
from src.okx_tda23_inside_context import patterns
from src.impulse_extreme_replay import filtered
from context39 import principal
from src.range_visits import observe

def qm_events(bars,step=300):
    """Same confirmed 2-right pivot geometry as existing M15 QM; 48-bar age."""
    pivots=[];used=set()
    for i,b in enumerate(bars):
        k=i-3
        if k>=2:
            p=bars[k]; peers=bars[k-2:k]+bars[k+1:k+3]
            hi=all(p['h']>x['h'] for x in peers);lo=all(p['l']<x['l'] for x in peers)
            if hi!=lo:
                d='H' if hi else 'L';v=p['h'] if hi else p['l'];item=(d,v,k)
                if pivots and pivots[-1][0]==d:
                    if v>pivots[-1][1] if hi else v<pivots[-1][1]:pivots[-1]=item
                else:pivots.append(item)
        if i==0:continue
        for a,n,h in reversed(list(zip(pivots[-14:],pivots[-14:][1:],pivots[-14:][2:]))):
            short=(a[0],n[0],h[0])==('H','L','H') and h[1]>a[1]
            long=(a[0],n[0],h[0])==('L','H','L') and h[1]<a[1]
            if not (short or long):continue
            d='short' if short else 'long';key=(d,h[2],n[2])
            if key in used or i-h[2]>48:continue
            since=bars[h[2]+1:i]
            if any(x['h']>h[1] if short else x['l']<h[1] for x in since+[b]):continue
            if any(x['c']<n[1] if short else x['c']>n[1] for x in since):continue
            if not (bars[i-1]['c']>=n[1]>b['c'] if short else bars[i-1]['c']<=n[1]<b['c']):continue
            used.add(key)
            yield dict(direction=d,shoulder=a[1],neckline=n[1],head=h[1],shoulder_open=bars[a[2]]['t'],head_open=bars[h[2]]['t'],shift_close=b['t']+step)
            break

def depth_ok(ctx,z,q,close):
    a=z['available_at'];seq=ctx.between('5m',a,close)
    if len(seq)!=(close-a)//300:return False
    long=q['direction']=='long';key='l' if long else 'h'
    if any((b['c']<z['low'] if long else b['c']>z['high']) for b in seq):return False
    # Ordinary FVG: full fill and non-deeper visits invalid. IFVG keeps
    # independently confirmed inversion & body-invalidated rule.
    if z['kind']=='IFVG':return True
    if any((b[key]<=z['low'] if long else b[key]>=z['high']) for b in seq):return False
    visits=[];active=False
    for b in seq:
        if b['t']>q['head_open']:break
        overlap=b['l']<=z['high'] and b['h']>=z['low']
        if overlap:
            x=b[key]
            if not active:visits.append(x)
            else:visits[-1]=(min if long else max)(visits[-1],x)
        active=overlap
    if not active:return False
    return len(visits)==1 or (visits[-1]<min(visits[:-1]) if long else visits[-1]>max(visits[:-1]))

class Scanner:
    def __init__(self,h):
        self.ctx=Context(h);self.h=h;self.idx=base.indexes(h)
        self.count=Counter();self.memo={}
    def at(self,tf,t,d):
        at=t//STEPS[tf]*STEPS[tf];k=(tf,at,d)
        if k not in self.memo:
            seq=self.ctx.prefix(tf,t,100)
            self.memo[k]=prior_poi_zones(seq,STEPS[tf],t,d)
        return self.memo[k]
    def origins(self,q,close):
        d=q['direction'];head=q['head'];t=q['head_open'];long=d=='long'
        out=[]
        for tf in ('1h','4h','1d'):
            for z in self.at(tf,t,d):
                if z['low']<=head<=z['high'] and depth_ok(self.ctx,z,q,close):
                    out.append(dict(z,tf=tf,role='HTF_POI'))
        return out
    def edge_context(self,q):
        ctx=self.ctx;t=q['head_open'];close=q['shift_close'];head=q['head'];long=q['direction']=='long'
        last=ctx.prefix('5m',close,1)[-1]['c']
        edges={}
        for tf in ('1d','4h','1h'):
            step=STEPS[tf];at=t//step*step;seq=ctx.prefix(tf,t,100)
            if len(seq)<12:continue
            k=('edges',tf,at)
            if k not in self.memo:
                self.memo[k]=(patterns(seq,step),principal(filtered(seq,step,t),seq)[0])
            ps,r=self.memo[k]
            if ps and 'IB' not in edges:
                m=ps[-1]
                # Mother known before head; current deviation first and only
                # swept edge, with return inside by confirmed M5 shift.
                prior=ctx.between('5m',m.formed,t)
                after=ctx.between('5m',t,close)
                if len(prior)==(t-m.formed)//300 and after and m.low<last<m.high:
                    clean=all(b['l']>=m.low and b['h']<=m.high for b in prior)
                    swept=head<m.low if long else head>m.high
                    opposite=any(b['h']>=m.high if long else b['l']<=m.low for b in after)
                    if clean and swept and not opposite:
                        edges['IB']=dict(tf=tf,low=m.low,high=m.high,formed=m.formed,role='IB')
            if r and 'RANGE' not in edges and r['confirmed_at']<=t:
                low,high=r['low'],r['high'];mid=(low+high)/2
                if not (head<low<last<mid if long else mid<last<high<head):continue
                first=r['first_opposite']+step;until=t//900*900
                bars=ctx.between('15m',first,until)
                if not bars or len(bars)!=(until-first)//900:continue
                # Exact boundary visits only. Near-POI rotation is separately
                # recognised by the existing contextual detector, not assumed.
                rot=observe(r,step,bars,until,[])
                if rot['status']!='observing' or rot['expected']!=q['direction']:continue
                # The actual deviation must not already have crossed the opposite edge.
                if any(b['h']>=high if long else b['l']<=low for b in ctx.between('5m',until,close)):continue
                edges['RANGE']=dict(tf=tf,low=low,high=high,formed=r['confirmed_at'],role='RANGE')
        return edges
    def plan_candidates(self,q,origins,edges,close):
        d=q['direction'];long=d=='long';ctx=self.ctx
        frames=base.snapshot_at(self.h,self.idx,close)['timeframes'];m=frames['5m']['bars']
        current=m[-1]['c'];head=q['head'];shift=q['shift_close']
        if any(b['l']<=head if long else b['h']>=head for b in m if b['t']>=shift):return []
        local=[]
        for z in prior_poi_zones(m[-80:],300,close,d):
            if (z['kind']=='IFVG' and q['head_open']<z['available_at']<=close) or (z['kind']=='FVG' and q['head_open']<=z['formed'] and shift<=z['available_at']<=close):
                local.append(z)
        out=[]
        for z in local:
            e=z['high'] if long else z['low'];a=z['available_at']
            if not (head<e<current if long else current<e<head):continue
            if any(b['l']<=e if long else b['h']>=e for b in m if b['t']>=a):continue
            p=structural_plan(frames,d,e,head,z,close,separate_fta=True)
            self.count[p['reason']]+=1
            if not all(k in p for k in ('stop_loss','take_profit','fta')):continue
            fta_zone=p.get('fta_zone')
            shiftprice=ctx.prefix('5m',shift,1)[-1]['c']
            if fta_zone and fta_zone['low']<=shiftprice<=fta_zone['high']:continue
            generic=dict(direction=d,entry_close_utc=close,htf='5m',poi_kind=z['kind'],poi_low=z['low'],poi_high=z['high'],poi_formed=z['formed'],poi_available_at=a,entry_mode='pending_limit_at_confirmed_shift',shift_close_utc=shift,neckline=q['neckline'],qm_head=q['head_open'],episode_id=f'{d}:m5:{shift}',paper_only=True,**p)
            for role,origin in ([('HTF_POI',max(origins,key=lambda o:STEPS[o['tf']]))] if origins else [])+list(edges.items()):
                r=dict(generic,model='M5_QM_'+role,group37='M5_QM_'+role,origin_poi=origin,context_roles=sorted((['HTF_POI'] if origins else [])+list(edges)))
                if role!='HTF_POI':
                    tp=origin['high'] if long else origin['low'];s=r['stop_loss']
                    if not (origin['low']<=e<(origin['high']+origin['low'])/2 if long else (origin['high']+origin['low'])/2<e<=origin['high']):continue
                    net=rr(e,s,tp)
                    if net<2:continue
                    r.update(take_profit=tp,target_kind=role+'_opposite_edge',rr_net_estimate=net,status='paper_candidate')
                    if abs(r['fta']-e)>abs(tp-e):r.update(fta=tp,fta_kind='opposite_edge',fta_zone=None)
                if r['status']!='paper_candidate':continue
                if not (e<r['fta']<=r['take_profit'] if long else r['take_profit']<=r['fta']<e):continue
                if any(b['h']>=r['take_profit'] if long else b['l']<=r['take_profit'] for b in m if b['t']>=shift):continue
                out.append(r)
        # One nearest confirmed target/entry per model and decision.
        best={}
        for p in out:
            k=p['model'];rank=(abs(p['take_profit']-p['entry']),-abs(p['entry']-p['stop_loss']))
            if k not in best or rank<best[k][0]:best[k]=rank,p
        return [v[1] for v in best.values()]
    def scan(self,start,end):
        result=[]
        for i,q in enumerate(qm_events(self.h['5m'])):
            shift=q['shift_close']
            if not start<=shift<end:continue
            self.count['M5_shifts']+=1
            # One close-known context evaluation per new M5 shift.
            edges=self.edge_context(q)
            for t in (shift,shift+300,shift+600):
                if t>=end:continue
                origins=self.origins(q,t)
                if not origins and not edges:continue
                self.count['context_windows']+=1
                for p in self.plan_candidates(q,origins,edges,t):
                    # preserve subsequent opportunities until accepted in portfolio,
                    # deduplicate candidates with a shared episode during admission
                    result.append(p)
            if i%1000==0:print('events',i,'proposals',len(result),flush=True)
        return result

def run(h,core,extra,ref):
    bars=h['5m'];times=[b['t'] for b in bars];cache={}
    s,rows,_=portfolio(core,bars,times,cache)
    assert [(r['id'],r['status']) for r in rows]==[(r['id'],r['status']) for r in ref]
    out={'core':s}
    # Independent route diagnostics and one combined candidate portfolio.
    for role in ('HTF_POI','RANGE','IB','all'):
        a=[p for p in extra if role=='all' or p['model']=='M5_QM_'+role]
        for name,stream in [('solo',a),('paired',core+a)]:
            s,rows,_=portfolio(stream,bars,times,cache)
            out[name+'_'+role]=s
            print(name,role,s,flush=True)
    return out

if __name__=='__main__':
    import sys
    hist,prop,archive,manifest,output=sys.argv[1:]
    h=json.loads(Path(hist).read_text());m=json.loads(Path(manifest).read_text())
    for tf,(_,step) in base.FRAMES.items():
        assert digest(h[tf])==m['history'][tf]['sha256']
        base.validate_history(h[tf],h[tf][0]['t'],h[tf][-1]['t']+step,step)
    core=stream_from(prop)
    start=base.utc_date(m.get('start',m.get('start_utc','')[:10]));end=base.utc_date(m.get('end_exclusive',m.get('end_exclusive_utc','')[:10]))
    scanner=Scanner(h)
    path=Path(output);path.mkdir(exist_ok=True)
    x=scanner.scan(start,end)
    (path/'proposals.json').write_text(json.dumps(x))
    (path/'counts.json').write_text(json.dumps(scanner.count,indent=2))
    print('scan',len(x),dict(scanner.count),flush=True)
    summary=run(h,core,x,json.loads(Path(archive).read_text())['rows'])
    (path/'summary.json').write_text(json.dumps(summary,indent=2))
