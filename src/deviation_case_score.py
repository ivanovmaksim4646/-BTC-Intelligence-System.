"""Post-recognition audit only. Never feed annotations into admission."""
import json, zipfile, hashlib, sys
from datetime import datetime, timezone
from pathlib import Path
import re

def score(case, reference):
    day=re.search(r'\d{4}-\d{2}-\d{2}',case['case'])[0]
    rows=[r for r in case['findings'] if r.get('geometry_status')=='candidate_geometry_only']
    def date(t):return datetime.fromtimestamp(t,timezone.utc).date().isoformat()
    def distinct(seq):return len({(r['direction'],r['shift_close'],r['entry'],r['stop']) for r in seq})
    candidates=[r for r in rows if date(r['shift_close'])==day]
    side=[r for r in candidates if r['direction']==reference['direction']]
    tf=[r for r in side if all(k not in reference or r[k]==reference[k] for k in ('shift_tf','range_tf'))]
    return dict(case=case['case'],window=len(rows),unique_geometry=distinct(rows),shift_day=len(candidates),
                expected_side=len(side),known_tf_and_side=len(tf),
                opposing_at_limit=sum(r.get('blocking_fta_observed') is True for r in tf),
                examples=[dict(entry=r['entry'],stop=r['stop'],range=r['range'],route=r['route'],
                    shift_tf=r['shift_tf'],decision_day=date(r['decision_at']),rr=r['rr_net_to_boundary'],
                    entry_error_pct=100*(r['entry']/reference['entry']-1) if 'entry' in reference else None)
                    for r in tf],validation='UNVERIFIED',promotion_allowed=False)

def audit(archive, cases):
    result=[]
    with zipfile.ZipFile(archive) as z:
        for c in cases:
            row=json.loads(z.read(c['name']+'.json'))
            if row['case']!=c['name']:raise ValueError('case mismatch')
            result.append(score(row,c['reference']))
    return dict(sha256=hashlib.sha256(Path(archive).read_bytes()).hexdigest(),cases=result,
        limits='UTC shift day is diagnostic only. No exact signal times. Same entry and stop on one shift may have multiple targets. ETH lacks a validated Shift label.')
if __name__=='__main__':
    from src.okx_deviation_case_replay import CASES
    print(json.dumps(audit(sys.argv[1],CASES),indent=2,allow_nan=False))
