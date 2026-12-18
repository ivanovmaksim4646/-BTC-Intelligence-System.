from src.impulse_extreme_replay import *
from src.range_visits import observe,zones
from functools import lru_cache
from collections import Counter
import bisect
h=json.loads(Path('history26.json').read_text())
from src.tda26 import daily
frames=dict(h,**{'1d':list(daily(h['4h']))})
ts={k:[x['t'] for x in v] for k,v in frames.items()}
@lru_cache(maxsize=2500)
def prior(lo,hi,confirm,until):
    ctx={k:frames[k][bisect.bisect_left(ts[k],confirm-60*86400):bisect.bisect_left(ts[k],until)] for k in ('1h','4h','1d')}
    return list(zones(ctx,dict(low=lo,high=hi,confirmed_at=confirm),until))
original=runner.sequence
def adaptive(b,step,m,sweep,d):
    status=original(b,step,m,sweep,d)
    if not status.startswith('wait_'):return status
    context=observe(b,step,m,sweep,prior(b['low'],b['high'],b['confirmed_at'],sweep))
    if context['status']=='observing' and context['expected']==d:return 'ok'
    return status
from unittest.mock import patch
start,end=map(runner.base.utc_date,(runner.base.START,runner.base.END))
with patch.object(runner.det,'range_hypotheses',filtered),patch.object(runner,'sequence',adaptive):
    ev,counts=runner.generate(h,start,end)
Path('dev28.json').write_text(json.dumps(ev))
print(len(ev),counts)
