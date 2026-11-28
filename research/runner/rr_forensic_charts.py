"""Self-contained archive chart viewer for all RR-rejected decisions."""
import json

def render(out,cases,bars):
    compact=[]
    for r in cases:
        i=r["idea"]
        compact.append(dict(id=r["id"],model=r["model"],time=i["shift_time"],side=i["d"],entry=i["entry_limit"],
                            stop=r["initial_sl"],target=r["targets"]["target"],fta=r["targets"]["fta"],target_kind=r["targets"]["target_kind"],
                            rr=r["net_rr"],gross=r["gross_rr"],poi=i.get("zone"),poi_tf=i["poi_tf"],
                            local=i.get("local_zone"),head=i.get("local_head"),neck=i.get("broken_pivot"),
                            major=r.get("diagnostic_major_target"),geometry=r["geometry"],
                            trial=r["original_trial"],alternative=r["major_trial"],path=r["raw_path"]))
    payload=json.dumps({"cases":compact,"bars":bars},separators=(",",":"),allow_nan=False).replace("</","<\\/")
    html=r'''<!doctype html><html lang="uk"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BTC | аудит усіх відхилень RR v9</title>
<style>body{font:15px system-ui;background:#f5f6f8;color:#18212d;margin:0 auto;max-width:1260px;padding:18px}h1{font-size:25px}h2{font-size:18px}select,button,input{font:inherit;padding:8px;max-width:100%}header{position:sticky;top:0;background:#f5f6f8;padding:8px 0;z-index:2}section{background:white;border:1px solid #dfe4ea;border-radius:8px;margin:12px 0;padding:12px}svg{width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}small{color:#5d6670}.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}label{font-weight:600}</style>
<h1>BTC — усі 663 RR-відхилення v9</h1>
<p>Історичні свічки Binance BTCUSDT USD-M. Це відхилені плани та гіпотетичні траєкторії, не виконані угоди. Час UTC. 324 різні геометрії Entry/SL/TP; моделі перетинаються.</p>
<header><div class="row"><label for="model">Модель</label><select id="model"></select><label for="case">Сетап</label><select id="case"></select><button id="prev">←</button><button id="next">→</button></div><div class="row"><label for="window">М15 після Shift</label><select id="window"><option value="12">12 год</option><option value="24" selected>24 год</option><option value="72">72 год</option></select><label><input id="showMajor" type="checkbox" checked> Старша ціль</label><label><input id="fit" type="checkbox" checked> Показати всі рівні</label></div></header>
<section id="meta"></section><div id="charts"></div><section><h2>Точний журнал симуляції</h2><pre id="details"></pre></section>
<script id="data" type="application/json">''' + payload + r'''</script><script>
"use strict";
const D=JSON.parse(document.getElementById("data").textContent), B=D.bars, C=D.cases, first=B[0][0];
const el=x=>document.getElementById(x), model=el("model"), selector=el("case");
const fmt=x=>Number(x).toLocaleString("en-US",{maximumFractionDigits:2}), utc=t=>new Date(t*1000).toISOString().slice(0,16).replace("T"," ");
const esc=s=>String(s).replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
let subset=C;
function options(){model.innerHTML='<option value="">Усі моделі</option>'+[...new Set(C.map(r=>r.model))].map(x=>'<option>'+esc(x)+'</option>').join("");}
function reload(){subset=C.filter(c=>!model.value||c.model===model.value);selector.innerHTML=subset.map(c=>'<option value="'+c.id+'">#'+c.id+" | "+utc(c.time)+" | "+(c.side===1?"LONG":"SHORT")+" | RR "+c.rr.toFixed(2)+"</option>").join("");update();}
function bars(lo,hi,tf){lo=Math.floor(lo/tf)*tf;hi=Math.floor(hi/tf)*tf;let out=[];for(let t=lo;t<hi;t+=tf){let i=(t-first)/300,n=tf/300;if(i<0||i+n>B.length)continue;let a=B[i],last=B[i+n-1],h=a[2],l=a[3];for(let j=i+1;j<i+n;j++){h=Math.max(h,B[j][2]);l=Math.min(l,B[j][3]);}out.push([t,a[1],h,l,last[4]]);}return out;}
function chart(c,tf,lo,hi,label){
 const xs=bars(lo,hi,tf);if(!xs.length)return "";
 let lv=[[c.entry,"#2458a6","Entry"],[c.stop,"#b53139","SL"],[c.target,"#207752","TP"],[c.fta,"#b27216","FTA"]];
 if(c.neck!=null)lv.push([c.neck,"#8058a4","Neckline"]);
 if(el("showMajor").checked&&c.major)lv.push([c.major.price,"#1b7d85","Major (diag.)"]);
 let z=[c.poi,c.local].filter(Boolean), values=xs.flatMap(x=>[x[2],x[3]]);
 if(el("fit").checked){values.push(...lv.map(x=>x[0]));for(const q of z)values.push(q.lo,q.hi);}
 let low=Math.min(...values),high=Math.max(...values),pad=(high-low)*.04||1;low-=pad;high+=pad;
 const W=1000,H=300,xw=W/xs.length,Y=p=>10+H*(high-p)/(high-low),X=t=>(t-xs[0][0])/tf*xw;
 let g=['<rect x="0" y="0" width="1000" height="320" fill="#fbfcfd"/>'];
 for(const [k,q] of z.entries()){const top=Math.max(0,Y(q.hi)),bottom=Math.min(320,Y(q.lo));if(bottom>top){let x=Math.max(0,X(q.born));g.push('<rect x="'+x+'" y="'+top+'" width="'+Math.max(0,W-x)+'" height="'+(bottom-top)+'" fill="'+(k===0?"#9570b8":"#5b87cf")+'" opacity=".15"><title>'+esc(q.kind+" "+fmt(q.lo)+"–"+fmt(q.hi))+'</title></rect>');}}
 for(let i=0;i<xs.length;i++){const [t,o,h,l,cl]=xs[i],cx=(i+.5)*xw,col=cl>=o?"#16805d":"#bf4545";g.push('<g><title>'+utc(t)+' O '+fmt(o)+' H '+fmt(h)+' L '+fmt(l)+' C '+fmt(cl)+'</title><path d="M'+cx+','+Y(h)+' V'+Y(l)+'" stroke="'+col+'"/><rect x="'+(cx-xw*.32)+'" y="'+Math.min(Y(o),Y(cl))+'" width="'+xw*.64+'" height="'+Math.max(1,Math.abs(Y(o)-Y(cl)))+'" fill="'+col+'"/></g>');}
 for(const [p,col,name] of lv){let y=Y(p);if(y>=0&&y<=320)g.push('<path d="M0,'+y+' H1000" stroke="'+col+'" stroke-dasharray="5 4"/><text x="1005" y="'+(y+4)+'" font-size="12" fill="'+col+'">'+esc(name+" "+fmt(p))+'</text>');}
 const vlines=[[c.time,"#654099","Shift"]];
 for(const [key,name,col] of [["entry_utc","Fill","#2458a6"],["fta_utc","FTA","#b27216"],["be_utc","BE","#777"],["exit_utc","Exit","#333"]])if(c.trial[key])vlines.push([Date.parse(c.trial[key])/1000,col,name]);
 for(const [t,col,name] of vlines){let x=X(t);if(x>=0&&x<=1000)g.push('<path d="M'+x+',0 V320" stroke="'+col+'" stroke-dasharray="3 3"/><text x="'+Math.min(960,x+2)+'" y="13" fill="'+col+'" font-size="11">'+name+'</text>');}
 for(let i=0;i<xs.length;i+=Math.max(1,Math.floor(xs.length/5))){g.push('<text x="'+(i*xw)+'" y="337" font-size="11" fill="#58616d">'+utc(xs[i][0]).slice(5)+'</text>');}
 return '<section><h2>'+label+'</h2><svg viewBox="0 0 1170 345">'+g.join("")+'</svg></section>';
}
function update(){const c=C.find(x=>x.id===Number(selector.value));if(!c)return;
 const t=c.time, hours=Number(el("window").value);
 el("meta").innerHTML='<h2>#'+c.id+' · '+esc(c.model)+' · '+(c.side===1?"LONG":"SHORT")+' · '+utc(t)+' UTC</h2><p>POI '+esc(c.poi?.kind||"—")+' '+c.poi_tf/60+'m · Entry '+fmt(c.entry)+' · SL '+fmt(c.stop)+' · TP '+fmt(c.target)+' ('+esc(c.target_kind)+') · FTA '+fmt(c.fta)+'</p><p>RR gross '+c.gross.toFixed(2)+' / net '+c.rr.toFixed(2)+' · Початковий план: '+esc(c.trial.outcome)+' · Major: '+esc(c.alternative?.outcome||"—")+'</p><small>Фіолетова зона — MTF POI, синя — M15 POI. Після Shift — майбутня історична траєкторія, не інформація на момент рішення.</small>';
 el("charts").innerHTML=chart(c,14400,t-7*86400,t+48*3600,"H4 — контекст")+chart(c,3600,t-48*3600,t+hours*3600,"H1 — структура")+chart(c,900,t-6*3600,t+hours*3600,"M15 — Shift та ретест")+chart(c,300,t-3600,t+6*3600,"M5 — точність виконання");
 el("details").textContent=JSON.stringify({geometry:c.geometry,original:c.trial,major:c.alternative,raw_path:c.path},null,2);
}
options();reload();model.onchange=reload;selector.onchange=update;el("window").onchange=update;el("showMajor").onchange=update;el("fit").onchange=update;el("prev").onclick=()=>{selector.selectedIndex=Math.max(0,selector.selectedIndex-1);update()};el("next").onclick=()=>{selector.selectedIndex=Math.min(subset.length-1,selector.selectedIndex+1);update()};
</script></html>'''
    (out/"charts.html").write_text(html,encoding="utf-8")
