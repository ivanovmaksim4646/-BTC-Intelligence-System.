"""Frozen #13 issued signal stream + independent range proposals. Research only."""
import json,sys,hashlib,datetime as dt
from collections import Counter,defaultdict
from bisect import bisect_right
from pathlib import Path
from src import okx_live_parity_replay_v1 as base
from src import okx_deviation_case_replay as det
from src.okx_deviation_entry_audit import assess_zone,apply_fta,STEPS,WATCH
from src.okx_m15_structural_gate import qm_shifts,ob_zones
from src.okx_entry_evidence_gate_v1 import prior_poi_zones
from src.okx_structural_trailing_research_v1 import advance
from src.deviation_regime import choose,phase
from src.okx_deviation_episode_research import episodes

def shifts(rows,step):
    # Frozen QM in bar units. Restrict H1 head-to-break to 12 actual hours.
    scale=step//900
    for i in range(0,len(rows),288):
      chunk=rows[max(0,i-299):i+288]
      for q in qm_shifts([dict(x,t=x['t']//scale) for x in chunk]):
        if q['shift_close']*scale<=rows[i]['t']:continue
        for k in ('shift_close','head_open','shoulder_open'):q[k]*=scale
        if q['shift_close']-step-q['head_open']<=43200:yield q

def generate(history,start,end):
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
            if not zones:continue
            m=prefix('15m',at,96*60)
            heads=[x for x in m if q['head_open']<=x['t']<q['head_open']+step and x['l' if long else 'h']==q['head']]
            if len(heads)!=1:continue
            t=heads[0]['t']
            shift=dict(tf=tf,direction=d,shift_close=at,shift_price=seq[-1]['c'])
            context={k:prefix(k,at,60*86400//v) for k,v in STEPS.items()}
            for rt in ('4h','1d'):
                size=STEPS[rt];key=(rt,t//size)
                if key not in cache:
                    history_tf=prefix(rt,t,60*86400//size)
                    cache[key]=det.range_hypotheses(history_tf,size,t)
                group=[];outside=[]
                for b in cache[key]:
                    if not (q['head']<b['low'] if long else q['head']>b['high']):continue
                    if b['confirmed_at']<m[0]['t']:continue
                    e=episodes(b,m,900,at)['current']
                    if not e or e['extreme_open']!=t or e['direction']!=d:continue
                    state=phase(b,d,m,t,at)
                    if state=='outside':outside.append((b,e))
                    if state in ('reclaimed','held'):
                        mh=det.midpoint_history(context[rt],size,b,e['sweep_open'])
                        group.append((dict(bounds=b,episode=e,midpoint_history=mh),state))
                status,chosen=choose(group)
                counts[status]+=1
                external=[]
                if chosen:
                    rec=next(x for x,_ in group if (x['bounds']['low'],x['bounds']['high'])==chosen)
                    b,e=rec['bounds'],rec['episode']
                    route=WATCH
                elif not group and len({(b['low'],b['high']) for b,e in outside})==1:
                    b,e=outside[0]
                    external=det.external_poi_evidence(context,STEPS,b,e)
                    if not external:continue
                    route='AGGRESSIVE_POI_PROXY'
                else:continue
                event=dict(at=at,range_tf=rt,bounds=b,episode=e,shift=shift,route=dict(route=route),external_poi_candidates=external)
                for z in zones:
                    a=assess_zone(event,z,m,btc=True)
                    if a.get('geometry_status') not in ('watch_only','candidate_geometry_only'):
                        counts.update(a['reasons']);continue
                    target=a['target_boundary_hypothesis'];entry=a['entry']
                    if any((x['h']>=target if long else x['l']<=target) for x in m if x['t']>=t):
                        counts['edge_already_hit']+=1;continue
                    if not (entry<shift['shift_price']<target if long else target<shift['shift_price']<entry):continue
                    fl=det.fta_context(context,STEPS,d,entry,target,at)
                    fs=det.fta_context(context,STEPS,d,shift['shift_price'],target,at)
                    a['blocking_fta_observed']=any(x and x['inside'] for x in fl['opposing'].values())
                    apply_fta(a,fs)
                    if a['reasons']:counts.update(a['reasons']);continue
                    levels=[x['low' if long else 'high'] for x in fl['opposing'].values() if x]
                    fta=min(levels+[target],key=lambda v:abs(v-entry))
                    out[at].append(dict(direction=d,entry=entry,stop_loss=a['stop'],take_profit=target,cost_bps=14,
                        entry_close_utc=at,paper_only=True,episode_id=f'{d}:m15:{at}',model='DEV26_'+route,
                        shift_close_utc=at,htf=tf,poi_kind=z['kind'],poi_available_at=z['available_at'],
                        management='fta_or_ltf_shift_be_v1',fta=fta,fta_kind='research_proxy',
                        range_tf=rt,range_bounds=a['range'],extreme_open=t,shift_tf=tf))
    return out,counts

def daily(h):
    for i,x in enumerate(h):
        if x['t']%86400 or i+6>len(h):continue
        seq=h[i:i+6]
        yield dict(t=x['t'],o=x['o'],c=seq[-1]['c'],h=max(y['h'] for y in seq),l=min(y['l'] for y in seq))

def replay(history,start,end,control,extras,mode):
    signals={}
    if mode!='deviation':
        for row in control['journal']:
            at=int(dt.datetime.fromisoformat(row['issued_at_utc']).timestamp())-base.LATENCY
            signals[at]={k:row[k] for k in ('direction','entry','stop_loss','take_profit','cost_bps','paper_only','episode_id','model','shift_close_utc','poi_kind','management','fta','fta_kind') if k in row}
            signals[at]['entry_close_utc']=at
    rows=[];used=set();reasons=Counter();bars=history['5m']
    for i,x in enumerate(bars):
        at=x['t']+300
        if not start<at<=end:continue
        now=base.now_at(at)
        if rows and rows[-1]['status'] in ('open','pending'):
            rows[-1]=advance(rows[-1],bars[max(0,i-359):i+1],now)
            if rows[-1]['status'] in ('open','pending'):
                if at in signals:reasons['baseline_busy']+=1
                continue
        p=signals.get(at)
        if not p:
            opts=[v for v in extras.get(at,[]) if (v['direction'],v['extreme_open']) not in used]
            if not opts or len({v['direction'] for v in opts})!=1:continue
            p=min(opts,key=lambda v:(v['shift_tf']!='1h',abs(v['take_profit']-v['entry']),-v['poi_available_at']))
        preview=dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,
                     generated_at_utc=now.isoformat(),decision=p['direction'].upper(),paper_signal=p)
        row=base.admit(preview,rows,now,enabled=True)
        if row:
            if 'extreme_open' in p:
                used.add((p['direction'],p['extreme_open']))
                row.update({k:p[k] for k in ('range_tf','range_bounds','extreme_open','shift_tf')})
            rows.append(row)
    report=base.report(rows,start,end,mode,0,0,len(extras),reasons)
    report.update(scope='Frozen #13 issued stream, conservative pending retest and external POI deviation. Research only.',evaluated_m5=(end-start)//300,skipped_active_m5=None,unique_qm_shifts=None)
    return report

def main():
    h=json.load(open(sys.argv[1]));c=json.load(open(sys.argv[2]))
    start,end=map(base.utc_date,(base.START,base.END))
    for k,v in h.items():
        assert hashlib.sha256(json.dumps(v,separators=(',',':'),sort_keys=True).encode()).hexdigest()==c['history'][k]['sha256']
    assert set(h)==set(base.FRAMES)
    # Verify fixed-stream reconstruction including costs and lifecycle.
    check=replay(h,start,end,c,{},'parity')
    assert check['stats']==c['stats'],check['stats']
    assert [(r['id'],r['status'],r.get('r_multiple')) for r in check['journal']]==[(r['id'],r['status'],r.get('r_multiple')) for r in c['journal']]
    print('control parity OK',flush=True)
    extra,counts=generate(h,start,end)
    print(counts,len(extra),flush=True)
    Path('events26.json').write_text(json.dumps(dict(events=extra,counts=counts)))
    for mode in ('deviation','combined'):
        result=replay(h,start,end,c,extra,mode)
        print(mode,result['stats'],result['profit_factor_usd'],result['closed_equity_drawdown_pct'])
        Path(mode+'.json').write_text(json.dumps(result,allow_nan=False))
if __name__=='__main__':main()
