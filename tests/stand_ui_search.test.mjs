import test from 'node:test';
import assert from 'node:assert/strict';
import { SearchController, resultsMarkup, displayPhoto, dialogFocusTarget } from '../src/product_search/web/static/stand/app.js';
import { createAPI } from '../src/product_search/web/static/stand/api.js';

const free = {ready:true,can_start:true,ui_locked:false,active_photo_check_id:null,cleanup_status:'CONFIRMED'};
const record = (id='first',extra={}) => ({id,state:'COMPLETED',stage:'FINISHED',outcome:'SUCCESS',history_status:'SAVED',available_combinations:['openclip','dinov2'],query:{regions:[],original_url:null},...extra});
const result = (combination='openclip',count=1,extra={}) => ({combination,candidate_count:count,completeness:'COMPLETE',history_status:'SAVED',ranking_status:count<10?'INSUFFICIENT_CANDIDATES':'COMPLETE',expected:{status:'NOT_PROVIDED'},rankings:['all_query_regions','assigned_pairs'].map(formula=>({formula,expected_rank:18,items:Array.from({length:Math.min(count,10)},(_,i)=>({candidate_id:'c'+i,rank:i+1,source_row:100+i,score:.8,photo_url:'/api/photo_check/first/candidates/c'+i+'/image'}))})),...extra});
function fixture(overrides={}) {
 const calls=[]; const store=new Map();
 const api={status:async()=>free,check:async id=>record(id),results:async(id,c)=>{calls.push(['results',id,c]);return result(c);},post:async(file,row,key)=>{calls.push(['post',file,row,key]);return {id:'first'};},...overrides};
 const controller=new SearchController(api,{storage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},uuid:()=> 'one-key',digest:async f=>f.name,onChange:()=>{}});
 return {controller,calls,store,api};
}
const photo = {name:'synthetic.png',type:'image/png',size:80};

test('empty/photo validation and control do not block search',async()=>{
 const {controller:c}=fixture(); await c.refresh(); assert.equal(c.canSubmit,false);
 await assert.rejects(c.chooseFile({...photo,type:'image/gif'}));
 await assert.rejects(c.chooseFile({...photo,size:20971521}));
 await c.chooseFile(photo); c.setControl('unknown row'); assert.equal(c.canSubmit,true);
 await c.submit(); assert.equal(c.state.check.id,'first');
});
test('double click admits one request; accepted result restores after refresh',async()=>{
 let release;const {controller:c,calls,store,api}=fixture({post:async(...args)=>{calls.push(['post',...args]);return new Promise(r=>{release=r;});}});
 await c.refresh(); await c.chooseFile(photo); const first=c.submit(); await Promise.resolve();
 await c.submit(); assert.equal(calls.filter(x=>x[0]==='post').length,1); release({id:'first'});await first;
 const resumed=new SearchController(api,{storage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},onChange:()=>{}});
 await resumed.refresh(); assert.equal(resumed.state.check.id,'first');assert.equal(calls.filter(x=>x[0]==='post').length,1);
});
test('lost reply retries exactly the same key and payload; editing is frozen',async()=>{
 let attempt=0;const {controller:c,calls}=fixture({post:async(...args)=>{calls.push(['post',...args]);if(!attempt++)throw new Error('offline');return {id:'first'};}});
 await c.refresh();await c.chooseFile(photo);c.setControl('118');await c.submit();
 assert.equal(c.state.uncertain,true);await assert.rejects(c.chooseFile({...photo,name:'other.png'}));
 c.setControl('999');assert.equal(c.state.control,'118');await c.submit();
 const posts=calls.filter(x=>x[0]==='post');assert.equal(posts.length,2);assert.equal(posts[0][3],posts[1][3]);assert.equal(posts[1][2],'118');
});
test('refresh restores global busy and failed polling cannot unlock it',async()=>{
 let offline=false;const {controller:c}=fixture({status:async()=>{if(offline)throw Error('offline');return {...free,can_start:false,ui_locked:true,active_photo_check_id:'remote'};},check:async id=>record(id,{state:'RUNNING',stage:'EMBEDDING'})});
 await c.refresh();assert.equal(c.locked,true);assert.equal(c.state.check.id,'remote');offline=true;await c.refresh();assert.equal(c.locked,true);assert.equal(c.canSubmit,false);
});
test('cleanup UNCONFIRMED allows viewing but forbids new search',async()=>{
 const {controller:c}=fixture({status:async()=>({...free,can_start:false,cleanup_status:'UNCONFIRMED',block_reason:'CLEANUP_UNCONFIRMED'})});
 await c.refresh();await c.chooseFile(photo);assert.equal(c.locked,false);assert.equal(c.canSubmit,false);
});
test('display switches GET results only, renders 2/4 lists and factual small count',async()=>{
 const {controller:c,calls}=fixture();await c.refresh();await c.openCheck('first');
 assert.equal((resultsMarkup(c.state).match(/class="ns-ranking"/g)||[]).length,2);
 await c.setDisplay('openclip','dinov2',true);
 assert.equal((resultsMarkup(c.state).match(/class="ns-ranking"/g)||[]).length,4);
 assert.equal(calls.filter(x=>x[0]==='post').length,0);assert.match(resultsMarkup(c.state),/Показан[оы]? 1 из 1/);
});
test('partial, missing rankings and unsaved complete are not represented as full success',async()=>{
 const {controller:c}=fixture();await c.refresh();await c.openCheck('first');
 c.state.results.openclip=result('openclip',0,{history_status:'FAILED',completeness:'PARTIAL',rankings:[],missing_parts:['assigned_pairs']});
 const html=resultsMarkup(c.state);assert.match(html,/Не сохранён в историю/);assert.match(html,/Часть результата недоступна/);assert.match(html,/Рейтинг недоступен/);assert.doesNotMatch(html,/Первые 10/);
});
test('NO_NAILS and terminal failure show reason instead of invented ranking',async()=>{
 const {controller:c}=fixture();await c.refresh();c.state.check=record('first',{outcome:'NO_NAILS',available_combinations:[]});assert.match(resultsMarkup(c.state),/Области не найдены/);
 c.state.check=record('first',{state:'INTERRUPTED',outcome:'RESTART_INTERRUPTED',available_combinations:[]});assert.match(resultsMarkup(c.state),/прервана/);
});
test('API sends multipart unchanged and marks known rejection vs ambiguous transport',async()=>{
 let sent;const api=createAPI(async(url,options)=>{sent={url,options};return new Response(JSON.stringify({id:'first'}),{status:202});});
 await api.post(new Blob(['photo'],{type:'image/png'}),'018','key');assert.equal(sent.url,'/api/photo_check');assert.equal(sent.options.headers['Idempotency-Key'],'key');assert.equal(sent.options.body.get('expected_source_row'),'018');assert.equal(sent.options.headers['Content-Type'],undefined);
 const rejected=createAPI(async()=>new Response(JSON.stringify({error:{code:'BUSY',message:'busy'}}),{status:409}));await assert.rejects(rejected.post(new Blob(),'', 'key'),e=>e.definite===true&&e.code==='BUSY');
});


test('command rejection message survives the status refresh',async()=>{
 const {controller:c}=fixture({post:async()=>{throw Object.assign(Error('Некорректный запрос'),{definite:true});}});
 await c.refresh();await c.chooseFile(photo);await c.submit();assert.equal(c.state.message,'Некорректный запрос');
});
test('new photo cannot be replaced by a slow previous GET',async()=>{
 let release;const {controller:c}=fixture({check:()=>new Promise(r=>{release=r;})});
 await c.refresh();const old=c.openCheck('old');await c.chooseFile(photo);release(record('old'));await old;
 assert.equal(c.state.check,null);assert.equal(c.state.savedId,null);
});
test('restored ambiguous POST only accepts same photo and preserves control/key',async()=>{
 const {controller:c,store,api,calls}=fixture({post:async()=>{throw Error('offline');}});
 await c.refresh();await c.chooseFile(photo);c.setControl('018');await c.submit();
 const restored=new SearchController(api,{storage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)},digest:async f=>f.name,onChange:()=>{}});
 await restored.refresh();assert.equal(restored.canSubmit,false);await assert.rejects(restored.chooseFile({...photo,name:'foreign.png'}));await restored.chooseFile(photo);assert.equal(restored.state.pending.key,'one-key');assert.equal(restored.state.control,'018');
});


test('result from another tab is never displayed under a local different photo',async()=>{
 const {controller:c}=fixture();await c.refresh();await c.chooseFile(photo);await c.openCheck('remote');
 assert.equal(c.state.check.id,'remote');assert.equal(c.state.file,photo);assert.equal(c.canSubmit,false);c.showDraft();assert.equal(c.state.check,null);assert.equal(c.canSubmit,true);
});
test('transient result failure is retried by refresh without another POST',async()=>{
 let attempts=0;const {controller:c,calls}=fixture({results:async(id,combo)=>{if(!attempts++)throw Error('offline');return result(combo);}});
 await c.refresh();await c.openCheck('first');assert.equal(c.state.results.openclip.unavailable,true);
 await c.refresh();assert.equal(c.state.results.openclip.completeness,'COMPLETE');assert.equal(calls.filter(x=>x[0]==='post').length,0);
});


test('only the latest detail request may open a candidate',async()=>{
 const pending={};const {controller:c}=fixture({candidate:async(id,candidate)=>new Promise(r=>{pending[candidate]=r;})});
 await c.refresh();await c.openCheck('first');const a=c.loadCandidate('a','openclip');const b=c.loadCandidate('b','openclip');pending.b({candidate_id:'b'});assert.equal((await b).candidate_id,'b');pending.a({candidate_id:'a'});assert.equal(await a,undefined);
});


test('partial results keep saved matches accessible without inventing ranks',async()=>{
 const {controller:c}=fixture();await c.refresh();await c.openCheck('first');
 c.state.results.openclip=result('openclip',18,{completeness:'PARTIAL',rankings:[],available_matches:[{candidate_id:'saved-match',catalog_photo_id:'1'}],missing_parts:['all_query_regions','assigned_pairs']});
 const html=resultsMarkup(c.state);assert.match(html,/data-candidate="saved-match"/);assert.match(html,/Доступные сопоставления/);assert.doesNotMatch(html,/Сходство 0/);
});


test('an ambiguous draft photo is retained for retry but never used as another check preview',async()=>{
 const {controller:c}=fixture({post:async()=>{throw Error('offline');}});await c.refresh();await c.chooseFile(photo);await c.submit();
 c.state.check=record('remote',{query:{original_url:'/api/photo_check/remote/assets/photo',regions:[]}});
 assert.equal(displayPhoto(c.state,'blob:pending').url,'/api/photo_check/remote/assets/photo');assert.equal(displayPhoto(c.state,'blob:pending').name,'Сохранённая фотография');assert.equal(c.state.file,photo);
});


test('observed control belongs to the displayed check, draft control survives return',async()=>{
 const {controller:c}=fixture();await c.refresh();await c.chooseFile(photo);c.setControl('118');await c.openCheck('remote');c.state.check.expected_source_row_input='205';
 assert.equal(displayPhoto(c.state,'blob:draft').control,'205');assert.equal(c.state.control,'118');c.showDraft();assert.equal(displayPhoto(c.state,'blob:draft').control,'118');
});


test('modal Tab and Shift+Tab wrap at both edges and recover focus outside dialog',()=>{
 const nodes=['close','masks'];assert.equal(dialogFocusTarget(nodes,'close',true),'masks');assert.equal(dialogFocusTarget(nodes,'masks',false),'close');assert.equal(dialogFocusTarget(nodes,'body',true),'masks');assert.equal(dialogFocusTarget(nodes,'close',false),null);assert.equal(dialogFocusTarget([],'body',true),null);
});


test('zero, one and nine candidates show factual lists without fabricated top10 or control',async()=>{
 for (const count of [0,1,9]) {
  const {controller:c}=fixture();await c.refresh();await c.openCheck('first');c.state.results.openclip=result('openclip',count);
  const html=resultsMarkup(c.state);assert.equal((html.match(/class="ns-result-card"/g)||[]).length,count*2);assert.ok(html.includes(`Показано ${count} из ${count}`));assert.doesNotMatch(html,/class="ns-position"/);
 }
});
