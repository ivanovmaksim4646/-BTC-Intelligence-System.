"""Research only. Track boundary visits independently of order outcomes."""
def sequence(bounds,step,bars,sweep,side):
    # B is the end of correction. Exclude its whole candle to avoid
    # inferring the order of its high and low. No entry before confirmation.
    lo,hi=bounds['low'],bounds['high']
    wanted={'long':'short','short':'long'}[bounds['impulse_direction']]
    first=bounds['first_opposite']+step
    if sweep<bounds['confirmed_at'] or sweep<first:return 'unconfirmed'
    pos=first
    for bar in bars:
        if bar['t']<first:continue
        if bar['t']>sweep:break
        if bar['t']!=pos:return 'history_gap'
        pos+=900
        low,high=bar['l']<=lo,bar['h']>=hi
        if low and high:return 'ambiguous'
        hit='long' if low else 'short' if high else None
        if bar['t']==sweep:
            if side!=hit:return 'wrong_sweep'
            return 'ok' if wanted==side else 'wait_'+wanted
        if hit==wanted:
            wanted='short' if wanted=='long' else 'long'
    return 'history_gap'
