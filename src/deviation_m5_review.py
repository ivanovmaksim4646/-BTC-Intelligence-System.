"""Read-only BTC review using artifacts from 50143554646 and 50259419817."""
import json, zipfile, sys
from collections import Counter

def classify(price,at,evidence):
    if evidence.get('at')!=at:return 'unknown'
    hits=[tf for tf,z in evidence.get('opposing',{}).items() if z and
          z['available_at']<=at and z['low']<=price<=z['high']]
    return sorted(hits) or 'no_observed_overlap'

def inspect(r,bars):
    at=r['decision_at'];shift=r['shift_close'];price=bars[shift-300]['c']
    if bars[at-300]['c']!=r['decision_close_price']:raise ValueError('M5 close mismatch')
    overlap=classify(price,shift,r['fta_at_proposed_limit'])
    entry=r['entry']
    first=next((x for t,x in sorted(bars.items()) if t>=at and x['l']<=entry<=x['h']),None)
    return dict(direction=r['direction'],entry=entry,shift=shift,shift_price=price,decision=at,
        range=r['range'],overlap=overlap,first_touch_bar=first,
        status='blocked_shift_inside_fta' if isinstance(overlap,list) else 'unverified',
        trade_allowed=False)

def main():
    with zipfile.ZipFile(sys.argv[1]) as z:
        rows=json.loads(z.read('BTC-2025-01-13.json'))['findings']
    data=json.load(open(sys.argv[2]))
    if [x['t'] for x in data]!=list(range(data[0]['t'],1736899200,300)):raise ValueError('coverage')
    bars={x['t']:x for x in data}
    out=[inspect(r,bars) for r in rows if r.get('geometry_status') in ('watch_only','candidate_geometry_only')]
    print(json.dumps(dict(counts=Counter(x['status'] for x in out),observations=out,
        limits='Touch through Jan 14 UTC only. No fill or outcome. Nearest opposing proxies from limit snapshot only. Later decisions have unknown shift context.'),indent=2))
if __name__=='__main__':main()
