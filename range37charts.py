import json,datetime,zoneinfo
h=json.load(open('../run26/history26.json'))
rs=json.load(open('range37solo.json'))['rows']
def dt(t):return datetime.datetime.fromtimestamp(t,zoneinfo.ZoneInfo('Europe/Warsaw')).strftime('%d.%m.%y %H:%M')
s="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>BTC · 7 сетапів</title><style>body{background:#0b1524;color:#e5edf7;font:16px/1.5 system-ui;max-width:980px;margin:auto;padding:16px}article{border-top:1px solid #54718c;padding:18px 0}svg{width:100%;background:#102138}h2{font-size:20px}p{color:#b6cadd}b{color:#ffc86e}</style><h1>BTC · Перевірка меж боковика</h1><p>OKX BTC-USDT-SWAP · час Варшави · симуляція №37, окрема модель. A і B — опорні екстремуми. Синя зона — межі після підтвердження. Золота — POI або рівень свіпу. Вертикальні лінії на M5 показують час рішення та виконання. Остання свічка старшого ТФ закрита на момент рішення.</p>"""
for i,r in enumerate(rs,1):
 p=r['plan'];b=p['origin_poi'];v=b['event'];t=p['entry_close_utc'];tf=b['tf'];end=r.get('closed_at',r['last_processed']+300)
 s+=f"""<article><h2>{i} / 7 · {dt(t)} · {p['direction'].upper()} · {'Стоп' if r['status']=='loss' else 'Скасовано до входу'}</h2><p>{tf.upper()} · {b['low']:,.1f} — {b['high']:,.1f} · {v.get('tf','')} {v.get('poi','свіп')} · {dt(v['at'])}</p>"""
 for top in (True,False):
  k=tf if top else '5m';step={'1h':3600,'4h':14400,'5m':300}[k]
  data=[x for x in h[k] if (b['A']-22*step if top else p['qm_head']-20*step)<=x['t'] and x['t']+step<=(t if top else min(end+4*step,t+100*step))]
  levels=[('Low',b['low'],'#86bbff'),('High',b['high'],'#86bbff')] if top else [('SL',p['stop_loss'],'#ff8787'),('Entry',p['entry'],'#ffda82')]
  L=min([x['l'] for x in data]+[j[1] for j in levels]);H=max([x['h'] for x in data]+[j[1] for j in levels])
  X=lambda a:25+775*(a-data[0]['t'])/step/len(data)
  Y=lambda a:24+244*(H-a)/(H-L)
  s+=f'<svg viewBox="0 0 960 310" fill="#dbeaff" font-size="15"><text x="10" y="17">{k.upper()}</text>'
  if top:
   x=X(b['formed']);s+=f'<rect x="{x}" width="{800-x}" y="{Y(b["high"])}" height="{Y(b["low"])-Y(b["high"])}" fill="#36629a" opacity=".32"/>'
   if 'low' in v:s+=f'<rect x="{x}" width="{800-x}" y="{max(0,Y(v["high"]))}" height="{min(273,Y(v["low"]))-max(0,Y(v["high"]))}" fill="#ffbc51" opacity=".24"/>'
  for a in data:
   x=X(a['t']+step/2);c='#4ed0b2' if a['c']>=a['o'] else '#f67a89'
   s+=f'<path d="M{x} {Y(a["l"])}V{Y(a["h"])}" stroke="{c}"/><path d="M{x} {Y(a["o"])}V{Y(a["c"])+0.1}" stroke="{c}" stroke-width="{510/len(data)}"/>'
  for label,value,c in levels:
   y=Y(value);s+=f'<path d="M25 {y}H800" stroke="{c}" stroke-dasharray="5 3"/><text x="808" y="{y+5}" fill="{c}">{label} {value:,.1f}</text>'
  for label,a in ([('A',b['A']),('B',b['B'])] if top else [('Shift',p['shift_close_utc']),('E',r.get('fill_bar'))]):
   if a and X(a)<=800:s+=f'<path d="M{X(a)} 22V270" stroke="#ffda82" stroke-dasharray="3 4"/><text x="{X(a)}" y="17">{label}</text>'
  s+=f'<text x="22" y="299">{dt(data[0]["t"])}</text><text x="800" text-anchor="end" y="299">{dt(data[-1]["t"]+step)}</text></svg>'
 s+=f"""<p>Вхід {p['entry']:,.1f} · SL {p['stop_loss']:,.1f} · TP {p['take_profit']:,.1f} · план {p['rr_net_estimate']:.2f}R після витрат. <b>{dt(end)}</b> — завершення. M5 показано до 100 свічок після рішення.</p></article>"""
assert s.count('<svg')==14
open('/mnt/data/BTC-37-ranges.html','w').write(s)
