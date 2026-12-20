from src.tda26 import *
from src import entry27
from management35 import advance_policy
from market34 import executable
from src.okx_deviation_case_replay import fta_context
from src.okx_deviation_entry_audit import STEPS
import csv
h=json.load(open('history26.json'));c=json.load(open('control.json'))
start,end=map(base.utc_date,(base.START,base.END))
for tf,v in h.items():
 assert hashlib.sha256(json.dumps(v,separators=(',',':'),sort_keys=True).encode()).hexdigest()==c['history'][tf]['sha256']
def deviations(path):
 return [p for vs in json.load(open(path)).values() for p in vs]
olddev=deviations("dev28.json")
extended=deviations("dev30.json")
extended+=deviations("devW.json")
plans=list(map(json.loads,open('plans28.jsonl')))
key=[p for p in plans if p["origin_poi"]["tf"]=="KEY"]
scan=list(map(json.loads,open("scan30.jsonl")))
base13={p["entry_close_utc"]:p for p in (x["base"] for x in scan)}
assert len(base13)==len(scan)
def eligible(p):
 return p["poi_kind"]=="IFVG" or p["model"]=="SESSION_SWEEP_M15_SHIFT"
legacy=[p for p in base13.values() if eligible(p)]
adjusted=[x["eligible"] for x in scan if x["eligible"]]
near=[x["near"] for x in scan if x["near"]]
fallback=[x["eligible"] or x["base"] for x in scan]
from bisect import bisect_left
bars=h['5m'];times=[b['t'] for b in bars]
cache={}
market_rejects=Counter()
frames=dict(h,**{'1d':list(daily(h['4h']))})
idx=base.indexes(frames)
def reject(reason):return {'reject_reason':reason},None
def path(p,policy='control',broad=False):
 original_plan=p
 if broad and p.get('entry_mode')!='market_next_m5_open':
  candidate,reason=market_plan(p)
  if candidate is not None:
   r=path(candidate,policy,False)
   if r and 'reject_reason' not in r[0]:return r
   reason=r[0].get('reject_reason','market_admission') if r else 'market_admission'
  r=path(p,policy,False)
  if r and 'reject_reason' not in r[0]:return ({**r[0],'market_fallback_reason':reason},r[1])
  return r
 t=p['entry_close_utc']
 now=base.now_at(t)
 market=p.get('entry_mode')=='market_next_m5_open'
 if market:
  i=bisect_left(times,t+300)
  if i<=0 or i>=len(bars):return reject('unavailable_open')
  if p.get('broad_market'):
   reason='ok' # market_plan already validated the observed open
  else:
   p,reason=executable(p,bars[i-1],bars[i])
  if p is None:
   return reject(reason)
  context={k:frames[k][max(0,(j:=bisect_right(idx[k],t-v))-60*86400//v):j] for k,v in STEPS.items()}
  f=fta_context(context,STEPS,p['direction'],p['entry'],p['take_profit'],t)
  if any(z and z['inside'] for z in f['opposing'].values()):return reject('market_open_inside_known_fta')
  long=p['direction']=='long'
  levels=[z['low' if long else 'high'] for z in f['opposing'].values() if z]
  p['fta']=min(levels+[p.get('fta') or p['take_profit'],p['take_profit']],key=lambda v:abs(v-p['entry']))
 preview=dict(source=base.VENUE,classification='paper_signal_preview_only',execution_enabled=False,generated_at_utc=now.isoformat(),decision=p['direction'].upper(),paper_signal=p)
 r=base.admit(preview,[],now,enabled=True)
 if not r:return None
 if r["eligible_from"]>times[-1]:return r,end
 i=bisect_left(times,r['eligible_from'])
 if market:
  assert r['eligible_from']==t+300==times[i]
  r.update(status='open',fill_bar=times[i])
 for j in range(i,len(bars)):
  r=advance_policy(r,bars[max(0,j-359):j+1],base.now_at(times[j]+300),policy)
  if r['status'] not in ('pending','open'):break
 return r,times[j]+300
def market_plan(p):
 # Causal market alternative for EVERY admitted model, not just deviations.
 # Same stop/target, at first executable M5 open after decision latency.
 t=p['entry_close_utc'];i=bisect_left(times,t+300)
 if i<=0 or i>=len(bars) or times[i]!=t+300:return None,'unavailable_open'
 b=bars[i-1];e=bars[i]['o'];s=p['stop_loss'];tp=p['take_profit'];long=p['direction']=='long'
 if b['t']!=t:return None,'history_gap'
 if (b['l']<=s or b['h']>=tp) if long else (b['h']>=s or b['l']<=tp):return None,'invalidated_during_latency'
 if not (s<e<tp if long else tp<e<s):return None,'market_geometry'
 if p.get('fta') is not None and not (e<p['fta'] if long else e>p['fta']):return None,'fta_reached'
 fee=e*p['cost_bps']/10000
 if (abs(tp-e)-fee)<2*(abs(e-s)+fee):return None,'net_rr_below_2'
 # Range candidates retain their range-specific geometry; unchanged market34
 # executable checks also ensure no limit-zone prerequisite for deviation route.
 if p.get('range_bounds'):
  from market34 import geometry_ok
  lo,hi=p['range_bounds']
  route=p.get('market_route',p['model'].removeprefix('EDGE_'))
  if not geometry_ok(p['direction'],lo,hi,e,s,tp,route):return None,'range_geometry'
 return dict(p,entry=e,entry_mode='market_next_m5_open',broad_market=True),'ok'

selected={}
def grouped(rows):
 g=defaultdict(list)
 for r in rows:g[r.get('model','unknown')].append(r)
 return g
def replay29(name,stream,policy='control',broad=False):
 selected[name]={}
 stats=Counter();market_rejects.clear()
 by=defaultdict(list)
 for p in stream:by[p['entry_close_utc']].append(p)
 eq=peak=1000.;dd=gain=loss=0;free=0;seen=set();taken=set();rows=[]
 for t,opts in sorted(by.items()):
  if t<free:
   stats["busy_times"]+=1
   continue
  if t in base13 and base13[t] in opts:p=base13[t]
  else:
   opts=[o for o in opts if (o['direction'],o.get('extreme_open',o.get('qm_head'))) not in taken]
   if not opts or len({o['direction'] for o in opts})!=1:continue
   if name=='26':p=min(opts,key=lambda o:(o['shift_tf']!='1h',abs(o['take_profit']-o['entry']),-o['poi_available_at']))
   else:p=min(opts,key=lambda o:('range_bounds' not in o,-len(set(o.get('tags',[]))),bool(o.get('ib_veto')),-o['shift_close_utc'],abs(o['take_profit']-o['entry']),-o['poi_available_at']))
  if p["episode_id"] in seen:
   stats["repeat_times"]+=1
   continue
  k=(policy,broad,json.dumps(p,sort_keys=True))
  if k not in cache:cache[k]=path(p,policy,broad)
  if not cache[k]:
   stats['not_admitted_market' if p.get('entry_mode')=='market_next_m5_open' else 'not_admitted_limit']+=1
   continue
  r,until=cache[k]
  if 'reject_reason' in r:
   market_rejects[r['reject_reason']]+=1
   stats['not_admitted_market']+=1
   continue
  free=until
  selected[name][r['id']]=p
  if r.get('market_fallback_reason'):stats['market_fallback_'+r['market_fallback_reason']]+=1
  seen.add(p['episode_id'])
  if p is not base13.get(t):taken.add((p['direction'],p.get('extreme_open',p.get('qm_head'))))
  pnl=eq*r.get('pnl_usd',0)/1000
  stats[r.get('cancel_reason',r['status'])]+=1
  rows.append(dict(r,range_tf=p.get('range_tf'),range_bounds=p.get('range_bounds'),market_route=p.get('market_route'),pnl_usd=pnl,risk_usd=r['risk_usd']*eq/1000,quantity_btc=r['quantity_btc']*eq/1000))
  eq+=pnl;peak=max(peak,eq);dd=max(dd,100*(peak-eq)/peak)
  gain+=max(0,pnl);loss-=min(0,pnl)
 if name=="13":
  ref=json.load(open({'13':'control','26':'combined','28':'full-all28'}[name]+'.json'))
  assert [(r['id'],r['status']) for r in rows]==[(r['id'],r['status']) for r in ref['journal']],name
  assert abs(eq-ref['stats']['equity_usd'])<1e-6
 closed=[r for r in rows if r['status'] in ('win','loss','be')]
 win=sum(r['status']=='win' for r in closed)
 halves=[sum(r['r_multiple'] for r in closed if (r['closed_at']<base.utc_date('2026-06-10'))==flag) for flag in (True,False)]
 res=dict(orders=len(rows),closed=len(closed),wins=win,wr=100*win/len(closed) if closed else None,pnl=eq/10-100,dd=dd,pf=gain/loss if loss else None,first_R=halves[0],second_R=halves[1],unclear=sum(r['status'].startswith('censored') for r in rows))
 print(name,*[round(x,3) if x!=None else '-' for x in res.values()],flush=True)
 Path('out35').mkdir(exist_ok=True)
 Path('out35/'+name+'.json').write_text(json.dumps(rows))
 print(dict(stats), 'market_rejections', dict(market_rejects),flush=True)
 return dict(res,**stats,market_rejection_reasons=dict(market_rejects),market_trades=sum(r.get('entry_mode')=='market_next_m5_open' for r in closed),
     models={k:dict(closed=len(v),wins=sum(r['status']=='win' for r in v),R=sum(r['r_multiple'] for r in v)) for k,v in grouped(closed).items()})


core=legacy+key
stream=core+extended
range_market=deviations("market34.json")+deviations("marketW.json")
for p in range_market:
 if p['market_route']=='CONSERVATIVE_RECLAIM_WAIT_RETEST':p['model']='EDGE_MARKET_RECLAIM_SHIFT'
occupied_times={p['entry_close_utc'] for p in stream}
broad_stream=stream+[p for p in range_market if p['entry_close_utc'] not in occupied_times]
policies={'35A_keep_limit_trail':'keep_trail','35B_opposing_BE':'opposing_be','35C_fixed_SL_TP':'fixed'}
results={'control32':replay29('control32',stream)}
ref=results['control32']
assert (ref['orders'],ref['closed'],ref['wins'])==(97,34,19) and abs(ref['pnl']-27.97064270141081)<1e-7,ref
assert ref['opposing_5m_shift_after_pre_entry_fta']+ref['opposing_15m_shift_after_pre_entry_fta']==24
results['core34']=replay29('core34',core)
assert (results['core34']['orders'],results['core34']['closed'],results['core34']['wins'])==(93,32,19)
for name,policy in policies.items():
 results[name]=replay29(name,stream,policy)
 results[name+'_market_or_limit']=replay29(name+'_market_or_limit',broad_stream,policy,True)
 results[name+'_without_deviation']=replay29(name+'_without_deviation',core,policy)
 results[name+'_without_deviation_market_or_limit']=replay29(name+'_without_deviation_market_or_limit',core,policy,True)
# Control of market impact without changing stop rules.
results['control32_market_or_limit']=replay29('control32_market_or_limit',broad_stream,'control',True)
# Same 24 canceled and 36 missed-TP plans independently replayed.
# This is a counterfactual diagnostic, NOT extra portfolio PnL.
audit=[]
for old in json.load(open('out35/control32.json')):
 reason=old.get('cancel_reason','')
 if not (reason.startswith('opposing_') or reason=='target_before_entry'):continue
 p=selected['control32'][old['id']]
 row={'id':old['id'],'original_reason':reason,'model':p['model'],'plan':p}
 for name,policy in policies.items():
  for suffix,broad in [('',False),('_market_or_limit',True)]:
   outcome=path(p,policy,broad)
   row[name+suffix]=outcome[0] if outcome else {'status':'not_admitted'}
 audit.append(row)
assert len(audit)==60
Path('out35/paired_60.json').write_text(json.dumps(audit,indent=2))
Path('out35/summary.json').write_text(json.dumps(results,indent=2))
