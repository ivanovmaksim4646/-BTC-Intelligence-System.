"""Research-only management policies; no live bot changes."""
from src.forward_paper_journal_v1 import advance as original, opposing_shift
from src.okx_structural_trailing_research_v1 import advance as trailing

def advance_policy(row,bars,now,policy):
    if policy=='control':
        return trailing(row,bars,now)
    # Caller supplies precisely one newly closed bar and its prior history.
    b=bars[-1]
    if b['t'] <= row['last_processed'] or b['t']+300>now.timestamp():
        return dict(row)
    if row['status']=='open' and policy=='keep_trail':
        return trailing(row,bars,now)
    # Disable FTA/opposing-shift cancellation and automatic management only,
    # retaining the identical fill, target-before-entry, stop-before-entry,
    # gap, and ambiguous-candle logic. Restore the original metadata.
    r=original({**row,'management':None},bars,now)
    if 'management' in row:r['management']=row['management']
    else:r.pop('management',None)
    if policy!='opposing_be' or row['status']!='open' or r['status']!='open' or r.get('be_trigger'):
        return r
    long=r['direction']=='long'
    e=r['entry']
    # Stop becomes effective NEXT bar; only tighten while price is favorable.
    if not (b['c']>e if long else b['c']<e):return r
    trigger=None
    if (b['t']+300)%900==0 and opposing_shift(bars,len(bars)-1,r['fill_bar'],r['direction'],'15m'):
        trigger='opposing_m15_shift'
    elif r.get('fta') is not None and abs(r['fta']-e)<=.5*abs(e-r['stop_loss']) and opposing_shift(bars,len(bars)-1,r['fill_bar'],r['direction'],'5m'):
        trigger='opposing_m5_shift_near_fta'
    if trigger:
        r.update(active_stop_loss=e,be_trigger=trigger,be_effective_from=b['t']+300)
    return r
