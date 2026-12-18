"""Frozen #26 signal stream. No execution. Price at first eligible M5 open."""
from src.okx_structural_trailing_research_v1 import advance
from src.okx_live_parity_replay_v1 import now_at
from collections import Counter
import json, hashlib, sys,datetime
from pathlib import Path
CLOSED={'win','loss','be'}
def simulate(p,i,bars,market):
    e=bars[i]['o'] if market else p['entry']
    s,t=p['stop_loss'],p['take_profit']
    d=1 if p['direction']=='long' else -1
    fee=e*p['cost_bps']/10000
    risk=(e-s)*d+fee
    if (e-s)*d<=0 or (t-e)*d<=0:return dict(status='outside')
    rr=((t-e)*d-fee)/risk
    if rr<2-1e-12:return dict(status='low_rr')
    qty=min(.01/risk,5/e)
    r=dict(p,status='open' if market else 'pending',entry=e,active_stop_loss=s,quantity_btc=qty,
           risk_usd=qty*risk,last_processed=bars[i]['t']-300,rr=rr)
    if market:r['fill_bar']=bars[i]['t']
    for j in range(i,len(bars)):
        r=advance(r,bars[max(0,j-359):j+1],now_at(bars[j]['t']+300))
        if r['status'] not in ('open','pending'):break
    return dict(status=r['status'],end=bars[j]['t']+300,entry=e,rr=rr,
                ret=r.get('pnl_usd',0),reason=r.get('exit_reason',r.get('cancel_reason')),r=r.get('r_multiple'))
def portfolio(signals,pairs,policy):
    eq=peak=1000.;dd=gain=loss=0;free=0;log={}
    for p in signals:
        uid=p['id'];l,m=pairs[uid]
        if p['decision']<free:
            log[uid]=dict(status='busy');continue
        side=1 if p['direction']=='long' else -1
        allow=m['status'] not in ('outside','low_rr')
        if policy=='hybrid_fta' and allow:allow=(p['fta']-m['entry'])*side>0
        use=policy=='market' or (policy.startswith('hybrid') and allow)
        r=m if use else l
        log[uid]=dict(r,mode='market' if use else 'limit')
        if 'end' not in r:continue
        free=r['end']
        pnl=eq*r['ret'];eq+=pnl;gain+=max(pnl,0);loss-=min(pnl,0)
        peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
    statuses=Counter(r['status'] for r in log.values())
    n=sum(statuses[x] for x in CLOSED)
    return dict(statuses=statuses,closed=n,wr=100*statuses['win']/n if n else None,pnl_pct=eq/10-100,dd=dd,pf=gain/loss if loss else None),log
def main():
    name=sys.argv[1] if len(sys.argv)>1 else 'combined'
    assert name in ('combined','deviation')
    src=json.load(open(name+'.json'));h=json.load(open('history26.json'));bars=h['5m']
    assert hashlib.sha256(json.dumps(bars,separators=(',',':'),sort_keys=True).encode()).hexdigest()==json.load(open('control.json'))['history']['5m']['sha256']
    index={b['t']:i for i,b in enumerate(bars)}
    signals=[];pairs={}
    for row in src['journal']:
        p={k:row[k] for k in ('id','direction','eligible_from','entry','stop_loss','take_profit','fta','management','cost_bps')}
        p['decision']=int(datetime.datetime.fromisoformat(row['issued_at_utc']).timestamp())-120
        assert p['decision']+300==p['eligible_from']
        signals.append(p)
        l,m=[simulate(p,index[p['eligible_from']],bars,flag) for flag in (False,True)]
        assert l['status']==row['status'] and (l['status'] not in CLOSED or abs(l['r']-row['r_multiple'])<1e-9)
        pairs[p['id']]=(l,m)
    assert len(pairs)==len(signals)==(182 if name=='combined' else 38)
    missed={x['id'] for x in src['journal'] if x.get('cancel_reason')=='target_before_entry'}
    assert len(missed)==(62 if name=='combined' else 1)
    out={};details={}
    for mode in ('limit','market','hybrid','hybrid_fta'):
        stats,log=portfolio(signals,pairs,mode)
        if mode=='limit':assert abs(stats['pnl_pct']-src['stats']['pnl_pct'])<1e-8
        stats['tp_first']=Counter((r.get('reason') or r['status']) for k,r in log.items() if k in missed)
        stats['tp_first_status']=Counter(r['status'] for k,r in log.items() if k in missed)
        stats['market_count']=sum(r.get('mode')=='market' and 'end' in r for r in log.values())
        out[mode]=stats;details[mode]=log
    out['isolated_tp_first']=Counter(pairs[k][1]['status'] for k in missed)
    print(json.dumps(out,indent=2));Path(name+'-summary27.json').write_text(json.dumps(out,indent=2))
    Path(name+'-detail27.json').write_text(json.dumps(details))
if __name__=='__main__':main()
