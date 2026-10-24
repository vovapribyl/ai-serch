import test from 'node:test';
import assert from 'node:assert/strict';
import {MaskDraft, SearchController, resultsMarkup} from '../src/product_search/web/static/stand/app.js';
import {createAPI} from '../src/product_search/web/static/stand/api.js';
const selection = {query:{available_region_ordinals:[1,2,3],enabled_region_ordinals:[1,3]},candidate_overrides:[{catalog_photo_id:'p2',enabled_region_ordinals:[]}]};
const record = id=>({id,kind:'INITIAL',state:'COMPLETED',outcome:'OK',available_combinations:[],query:{regions:[1,2,3].map(ordinal=>({ordinal,enabled:true}))}});
function fixture(overrides={},store=new Map()) {
 const calls=[]; const storage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)};
 const api={status:async()=>({ready:true,can_start:true,ui_locked:false}),check:async id=>record(id),maskSelection:async()=>structuredClone(selection),recalculate:async(...args)=>{calls.push(args);return {id:'variant'};},...overrides};
 const c=new SearchController(api,{storage,uuid:()=> 'mask-key'});c.state.status={ready:true,can_start:true};c.state.check=record('base');return {c,calls,store,api,storage};
}
test('full draft preserves other overrides, empty excludes, all removes override, cancel does not send',async()=>{
 const {c,calls}=fixture();await c.beginMasks({catalog_photo_id:'p1',regions:[{ordinal:1},{ordinal:2}]});
 assert.ok(c.state.maskDraft);const d=c.state.maskDraft;d.toggle('p1',1,false);d.toggle('p1',2,false);
 assert.deepEqual(d.body().candidate_overrides,[{catalog_photo_id:'p1',enabled_region_ordinals:[]},{catalog_photo_id:'p2',enabled_region_ordinals:[]}]);
 d.toggle('p1',1,true);d.toggle('p1',2,true);assert.deepEqual(d.body().candidate_overrides,selection.candidate_overrides);
 c.cancelMasks();assert.equal(c.state.maskDraft,null);assert.equal(calls.length,0);
});
test('empty query stays draft and does not POST',async()=>{
 const {c,calls}=fixture();await c.beginMasks();c.state.maskDraft.toggle('query',1,false);c.state.maskDraft.toggle('query',3,false);await c.submitMasks();assert.equal(calls.length,0);assert.match(c.state.maskMessage,/хотя бы одну/);assert.ok(c.state.maskDraft);
});
test('definite rejection keeps choices and source untouched',async()=>{
 const {c}=fixture({recalculate:async()=>{throw Object.assign(Error('busy'),{definite:true});}});await c.beginMasks();c.state.maskDraft.toggle('query',1,false);await c.submitMasks();assert.deepEqual(c.state.maskDraft.body().query.enabled_region_ordinals,[3]);assert.equal(c.state.check.id,'base');assert.equal(c.state.pendingRecalculation,null);
});
test('ambiguous reply freezes draft, survives refresh, retries same body and key',async()=>{
 const sent=[];let attempt=0;const {c,storage,api}=fixture({recalculate:async(...args)=>{sent.push(args);if(!attempt++)throw Error('offline');return {id:'variant'};}});
 await c.beginMasks();c.state.maskDraft.toggle('query',1,false);await c.submitMasks();assert.ok(c.state.pendingRecalculation);c.cancelMasks();assert.ok(c.state.maskDraft);
 const restored=new SearchController(api,{storage,uuid:()=> 'wrong-new-key'});await restored.refresh();await restored.beginMasks();await restored.submitMasks();assert.deepEqual(sent[0],sent[1]);assert.equal(restored.state.savedId,'variant');assert.equal(restored.state.maskDraft,null);
});
test('accepted variant clears old ratings and duplicate click sends only once',async()=>{
 let release;const sent=[];const {c}=fixture({recalculate:async(...args)=>{sent.push(args);return new Promise(r=>release=r);}});c.state.results={old:{rankings:[]}};await c.beginMasks();const first=c.submitMasks();await c.submitMasks();assert.equal(sent.length,1);release({id:'variant'});await first;assert.equal(c.state.maskDraft,null);assert.equal(c.state.savedId,'variant');assert.deepEqual(c.state.results,{});
});
test('excluded candidate stays reachable outside complete rankings',()=>{
 const {c}=fixture();c.state.check.available_combinations=['openclip'];c.state.comboA='openclip';c.state.maskSelection=selection;c.state.results.openclip={completeness:'COMPLETE',history_status:'SAVED',candidate_count:0,expected:{status:'NOT_PROVIDED'},rankings:[],available_matches:[{candidate_id:'hidden',catalog_photo_id:'p2'}]};assert.match(resultsMarkup(c.state),/data-candidate="hidden"/);
});
test('mask GET and full JSON POST carry correct identity',async()=>{
 const calls=[];const api=createAPI(async(url,opts)=>{calls.push([url,opts]);return new Response('{}');});await api.maskSelection('base');await api.recalculate('base',{query:{enabled_region_ordinals:[3]},candidate_overrides:[]},'key');assert.equal(calls[0][0],'/api/photo_check/base/mask-selection');assert.equal(calls[1][0],'/api/photo_check/base/recalculate');assert.equal(calls[1][1].headers['Idempotency-Key'],'key');assert.equal(JSON.parse(calls[1][1].body).query.enabled_region_ordinals[0],3);
});
