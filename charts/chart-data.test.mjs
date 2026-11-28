import test from 'node:test';import assert from 'node:assert/strict';import {candles,gaps,annotations,alignedContext} from './chart-data.mjs';
const now=1800;const b=(t,o,h,l,c)=>({t,o,h,l,c});const doc={source:'OKX BTC-USDT-SWAP',status:'verified',collected_at_utc:new Date(now*1000).toISOString(),timeframes:{'5m':{status:'ok',bars:[b(300,10,11,9,10),b(600,12,13,11,12),b(900,14,15,13,14)]}}};
test('real OHLC shape and bullish gap',()=>{let x=candles(doc,'5m',now);assert.equal(x.length,3);assert.equal(gaps(x,'5m')[0].low,11);});
test('reject stale, wrong venue, open, duplicate and invalid candles',()=>{assert.throws(()=>candles(doc,'5m',now+901));assert.throws(()=>candles({...doc,source:'Kraken'},'5m',now));for(const bar of [b(1800,10,11,9,10),b(600,10,11,9,10),b(900,10,8,9,10)]){let x=structuredClone(doc);x.timeframes['5m'].bars[2]=bar;assert.throws(()=>candles(x,'5m',now));}});
test('no FVG across missing candles',()=>{let x=candles(doc,'5m',now);x[2].time+=300;assert.deepEqual(gaps(x,'5m'),[]);});

test('annotation context rejects mismatched close and stale POI',()=>{const bars=candles(doc,'5m',now);const ctx={source:doc.source,generated_at_utc:new Date(now*1000).toISOString(),timeframes:{'5m':{status:'observed',last_closed_candle_open_s:900,last_closed_candle_close_s:1200,last_close:14}}};assert.ok(alignedContext(doc,ctx,'5m',bars,now));ctx.timeframes['5m'].last_close=99;assert.equal(alignedContext(doc,ctx,'5m',bars,now),null);const a=annotations(doc,bars,'5m',ctx,{source:doc.source,evaluated_at_utc:new Date(0).toISOString(),classification:'futures_research_only'},now);assert.equal(a.poiAvailable,false);assert.equal(a.marks.length,0);assert.equal(a.zones.length,1);});

import {advisoryLiquidationZones} from './chart-data.mjs';
test('advisory liquidation zones reject stale and invalid levels',()=>{
  const now=1795887300000;
  const doc={classification:'advisory_only',liquidation_visual:{model_zone_chart:{status:'provider_estimate',asof:now/1000,price:59000,zones:{LONG:[{low:58000,high:58500,mid:58250,estimated_usd:100000}],SHORT:[{low:60000,high:60500,mid:60250,estimated_usd:200000}]}}}};
  assert.equal(advisoryLiquidationZones(doc,now).rows.length,2);
  assert.equal(advisoryLiquidationZones(doc,now+900001),null);
  doc.liquidation_visual.model_zone_chart.zones.LONG[0].high=60000;
  assert.equal(advisoryLiquidationZones(doc,now),null);
});
