"""Audit admission latency against the existing M15 pending-limit window.
H1 has no equivalent verified window. Never infer execution or change orders.
"""
import json,zipfile,sys
from collections import Counter

def review(rows):
    counts=Counter()
    evidence=[]
    for row in rows:
        if row.get('geometry_status')!='candidate_geometry_only':continue
        delay=row['decision_at']-row['shift_close']
        if delay<0:raise ValueError('decision before shift')
        if row['shift_tf']=='15m':
            status='within_m15_window' if delay<1800 else 'requires_fresh_shift'
        else:status='window_unknown'
        counts[status]+=1
        evidence.append(dict(shift=row['shift_close'],direction=row['direction'],entry=row['entry'],
            delay_minutes=delay/60,route=row['route'],timing=status,trade_allowed=False))
    return dict(counts=dict(counts),observations=evidence)

if __name__=='__main__':
    with zipfile.ZipFile(sys.argv[1]) as archive:
        print(json.dumps({n:review(json.loads(archive.read(n))['findings']) for n in archive.namelist()
                          if n.endswith('.json') and not n.endswith('summary.json')},indent=2))
