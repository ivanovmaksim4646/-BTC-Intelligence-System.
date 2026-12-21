"""Offline-only, disjoint annual evaluation of frozen #37 paper modules."""
import json, sys, runpy, zipfile
from collections import defaultdict
from pathlib import Path
from study37 import base, portfolio, lines, digest
from audit_modules37 import compare

START, END = '2022-10-01', '2023-10-01'
OUT = Path('out38')
REGISTRY = json.loads(Path(__file__).with_name('registry38.json').read_text())

def write(path, obj):
    path.write_text(json.dumps(obj, allow_nan=False, indent=2))

def prepare():
    start, end = map(base.utc_date, (START, END))
    assert end-start == 365*86400
    h = {tf:base.download(tf,start,end) for tf in base.FRAMES}
    OUT.mkdir(exist_ok=True)
    ref = dict(start=START,end_exclusive=END,venue=base.VENUE,
               history={tf:dict(sha256=digest(b),bars=len(b)) for tf,b in h.items()})
    write(OUT/'manifest.json', ref)
    write(Path('control.json'), ref)
    Path('history26.json').write_text(json.dumps(h))

def streams():
    streams={k:[] for k in REGISTRY}
    for v in lines('scan30.jsonl'):
        p=v['base']
        if p['poi_kind']=='IFVG' or p['model']=='SESSION_SWEEP_M15_SHIFT':
            streams['core37'].append(dict(p,group37='core_struct'))
    for p in lines('plans28.jsonl'):
        if p['origin_poi']['tf']=='KEY':
            streams['core37'].append(dict(p,group37='core_key'))
    for src in ('dev30','devW','dev28'):
        key='solo_ranges28' if src=='dev28' else 'solo_ranges32'
        for vs in json.loads(Path(src+'.json').read_text()).values():
            streams[key].extend(dict(p,group37=src) for p in vs)
    unknown=defaultdict(int)
    for p in lines('sources36.jsonl'):
        key='solo_'+p['model']
        if key not in streams:
            unknown[key]+=1
            continue
        streams[key].append(dict(p,group37=p['model']))
    return streams,dict(unknown)

def metrics_match(k,rows):
    ref=REGISTRY[k]
    s=base.stats(rows)
    assert (len(rows),s['wins'],s['wins']+s['losses']+s['be'])==(ref['orders'],ref['wins'],ref['closed'])
    assert abs(s['total_r']-ref['R'])<1e-7 and abs(s['pnl_pct']-ref['pnl'])<1e-7
    equity=peak=1000.
    dd=0
    for r in rows:
        equity+=r.get('pnl_usd',0)
        peak=max(peak,equity)
        dd=max(dd,100*(peak-equity)/peak)
    assert abs(dd-ref['dd'])<1e-7

def parity(path):
    with zipfile.ZipFile(path) as z:
        journals={k:json.loads(z.read(k+'.json'))['rows'] for k in REGISTRY}
    for k,rows in journals.items():
        metrics_match(k,rows)
    summary=compare(journals)
    assert len(journals)==19 and summary['distinct_plans']==333
    assert sum(map(len,journals.values()))==511
    print('Archived journal accounting verified',summary['windows'])

def evaluate(h, start, end, modules):
    bars=h['5m']
    times=[x['t'] for x in bars]
    journals,summary={},{}
    OUT.mkdir(exist_ok=True)
    for k,stream in modules.items():
        assert k in REGISTRY
        # The exclusive boundary cannot admit a new order.
        eligible=[p for p in stream if start<=p['entry_close_utc']<end]
        stats,rows,blocked=portfolio(eligible,bars,times,{},cancel=True)
        assert all(r['paper_only'] and r.get('active_stop_loss',r['stop_loss'])==r['stop_loss'] for r in rows)
        assert abs(sum(r.get('pnl_usd',0) for r in rows)/10-stats['pnl'])<1e-7
        stats.update(proposals=len(eligible),excluded_boundary=len(stream)-len(eligible))
        journals[k]=rows
        summary[k]=stats
        write(OUT/(k+'.json'),dict(rows=rows,blocked=blocked,stats=stats))
        print(k,json.dumps(stats))
    assert set(summary)==set(REGISTRY)
    write(OUT/'overlap.json',compare(journals))
    write(OUT/'summary.json',summary)

def finish():
    ref=json.loads((OUT/'manifest.json').read_text())
    assert (ref['start'],ref['end_exclusive'])==(START,END)
    h=json.loads(Path('history26.json').read_text())
    start,end=map(base.utc_date,(START,END))
    for tf,(_,step) in base.FRAMES.items():
        base.validate_history(h[tf],base.first_required(start,step),end,step)
        assert digest(h[tf])==ref['history'][tf]['sha256']
    modules,unknown=streams()
    write(OUT/'unregistered.json',unknown)
    evaluate(h,start,end,modules)

if __name__=='__main__':
    base.START,base.END=START,END
    stage=sys.argv[1]
    if stage=='prepare': prepare()
    elif stage=='parity': parity(sys.argv[2])
    elif stage=='finish': finish()
    elif stage in ('rec28','plans28','scan30','sources36','dev28','dev30'):
        sys.argv=sys.argv[1:]
        runpy.run_module(stage,run_name='__main__',alter_sys=True)
    else: raise ValueError(stage)
