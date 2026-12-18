"""Research classification of already detected ranges. No order authority."""
import json, zipfile, sys
from collections import Counter, defaultdict

def phase(b,side,bars,start,at):
    # Mirror shorts so the swept boundary is always below the range.
    s={'long':1,'short':-1}[side]
    edge,far=sorted([s*b['low'],s*b['high']])
    seq=[x for x in bars if start<=x['t'] and x['t']+900<=at]
    if start<b['confirmed_at'] or not seq or [x['t'] for x in seq]!=list(range(start,at,900)):
        return 'unknown'
    state='pending'
    floor=None
    for i,x in enumerate(seq):
        low,high=sorted([s*x['l'],s*x['h']])
        c=s*x['c']
        if high>far:return 'opposite_or_ambiguous'
        if i==0 and low>=edge:return 'unknown'
        if c>edge:
            if state in ('reclaimed','held') and low<=edge:state='held'
            elif state!='held':state='reclaimed'
            floor=None
        elif c==edge:
            state='pending'
            floor=None
        elif floor is not None and c<floor:
            state='continuation'
        elif high>=edge and i and s*seq[i-1]['c']<edge:
            floor=low
            state='failed_reclaim'
        elif state not in ('failed_reclaim','continuation'):
            state='outside'
    return state

def choose(group):
    # Compare only the same event, TF and observation time. No PnL or labels.
    options=defaultdict(set)
    for r,state in group:
        if state not in ('held','reclaimed'):continue
        b=r['bounds'];m=r['midpoint_history']
        key=(b['low'],b['high'])
        options[key].add((int(state=='held'),int(b['method']=='structural_correction_bos'),
                         (m['reactions']>m['passages'])-(m['reactions']<m['passages'])))
    if not options:return 'no_reclaim',None
    # Keep ties and conflicts unresolved. Midpoint alone never breaks a tie.
    best=[k for k in options if any(all(
        all(a>=b for a,b in zip(v,w)) and v[:2]!=w[:2]
        for j in options if j!=k for w in options[j]) for v in options[k])]
    if len(best)!=1:return 'ambiguous',None
    return ('single' if len(options)==1 else 'preferred'),best[0]

def audit(rows,bars,end):
    idx={x['t']:x for x in bars}
    groups=defaultdict(list);counts=Counter();seen=set()
    for r in rows:
        at=r['observed_at'];e=r['episode'];q=r['shift'];b=r['bounds']
        t=e['extreme_open'];d=e['direction']
        if q['shift_close']>at or idx[q['shift_close']-900]['c']!=q['shift_price'] or idx[t]['l' if d=='long' else 'h']!=e['extreme']:
            raise ValueError('archive mismatch')
        key=(at,r['range_tf'],d,t)
        ident=(key,b['low'],b['high'],b['method'],b['impulse_end'],b['first_opposite'])
        if ident in seen:continue
        seen.add(ident)
        state=phase(b,d,bars,t,at)
        groups[key].append((r,state))
        counts[state]+=1
    decisions=[];follow=Counter()
    for k,g in sorted(groups.items()):
        status,bounds=choose(g)
        decisions.append([*k,status,bounds])
        # Separate retrospective observation. Never feeds into choose().
        for r,state in g:
            if state not in ('outside','failed_reclaim','reclaimed','held'):continue
            for at in range(k[0]+900,min(end,k[0]+14400)+1,900):
                new=phase(r['bounds'],k[2],bars,k[3],at)
                if new in ('continuation','opposite_or_ambiguous') or (new=='held' and state!='held'):
                    follow[state+'->'+new]+=1
                    break
            else:follow[state+'->unresolved']+=1
    return dict(states=dict(counts),decisions=decisions,choices=dict(Counter(x[4] for x in decisions)),
                follow_up_4h=dict(follow),trade_allowed=False)

if __name__=='__main__':
    data=json.load(open(sys.argv[1]));m=json.load(open(sys.argv[2]))
    btc=[]
    for i in range(0,len(m)-2):
        a,b,c=m[i:i+3]
        if a['t']%900:continue
        assert a['t']+600==b['t']+300==c['t']
        btc.append(dict(t=a['t'],l=min(x['l'] for x in (a,b,c)),h=max(x['h'] for x in (a,b,c)),c=c['c']))
    data['BTC-2025-01-13']=btc
    with zipfile.ZipFile(sys.argv[3]) as z:
        out={name:audit(json.loads(z.read(name+'.json'))['recognitions'],bars,bars[-1]['t']+900) for name,bars in data.items()}
    print(json.dumps(out,indent=2))
