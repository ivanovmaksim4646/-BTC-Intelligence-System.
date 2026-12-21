"""Read-only comparison of independent #37 journals. No portfolio or signals."""
import json
import sys
import zipfile
from collections import defaultdict, Counter


def compare(journals):
    events = defaultdict(lambda: defaultdict(list))
    stats = {}
    for module, rows in journals.items():
        stats[module] = dict(orders=len(rows), statuses=dict(Counter(r['status'] for r in rows)),
                             net_R=sum(r.get('r_multiple', 0) for r in rows))
        for r in rows:
            p = r['plan']
            if not r['paper_only'] or p.get('entry_mode','pending_limit_at_confirmed_shift') != 'pending_limit_at_confirmed_shift':
                raise ValueError('only #37 paper limits supported')
            t = p['entry_close_utc']
            if max(p['shift_close_utc'],p['poi_available_at']) > t or r['eligible_from'] != t+300:
                raise ValueError('misaligned proposal')
            key = (r['source'], t)
            geometry = tuple(r[k] for k in ('direction','entry','stop_loss','take_profit'))
            events[key][geometry].append(dict(module=module, model=r['model'], id=r['id']))
    report = []
    for (venue, t), plans in sorted(events.items()):
        sides = {k[0] for k in plans}
        kind = ('opposing' if len(sides)>1 else 'different_terms' if len(plans)>1
                else 'exact' if len(next(iter(plans.values())))>1 else 'single')
        report.append(dict(venue=venue, decision=t, kind=kind, plans=[
            dict(direction=d, entry=e, stop=s, target=tp, reasons=refs)
            for (d,e,s,tp),refs in plans.items()]))
    return dict(modules=stats, windows=dict(Counter(x['kind'] for x in report)),
                distinct_plans=sum(len(x['plans']) for x in report), events=report)


def read(path):
    with zipfile.ZipFile(path) as archive:
        summary = json.loads(archive.read('summary.json'))
        journals = {k:json.loads(archive.read(k+'.json'))['rows'] for k in summary
                    if k=='core37' or k.startswith('solo_')}
        if len(journals)!=19:
            raise ValueError('incomplete #37 archive')
        result = compare(journals)
        for k, stats in result['modules'].items():
            if stats['orders']!=summary[k]['orders'] or abs(stats['net_R']-summary[k]['R'])>1e-7:
                raise ValueError(k)
        return result


if __name__=='__main__':
    print(json.dumps(read(sys.argv[1]), indent=2, allow_nan=False))
