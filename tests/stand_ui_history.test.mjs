import test from 'node:test';
import assert from 'node:assert/strict';
import {SearchController,historyMarkup,displayPhoto} from '../src/product_search/web/static/stand/app.js';
import {createAPI} from '../src/product_search/web/static/stand/api.js';
const free={ready:true,can_start:true,ui_locked:false};
const group={root_photo_check_id:'root',root_deleted:true,check_count:23,latest_created_at:'2026-10-22T10:00:00Z'};
const entry=id=>({id,kind:'MASK_RECALCULATION',root_photo_check_id:'root',parent_photo_check_id:'removed',created_at:'2026-10-22T10:00:00Z',state:'COMPLETED',outcome:'OK',expected_source_row_input:'118',duration_ms:120,thumbnail_url:null});
const record=id=>({...entry(id),query:{original_url:'/api/photo_check/'+id+'/assets/saved',regions:[{ordinal:2,enabled:true},{ordinal:3,enabled:false}],completeness:'PARTIAL'},history_status:'PARTIAL',available_combinations:[],processing:{id:'pinned',models:[]},corpus_version:'frozen'});
function setup(overrides={}){
 const calls=[];
 const api={status:async()=>free,check:async id=>record(id),history:async(root,cursor)=>{calls.push([root,cursor]);return root?{group,items:Array.from({length:cursor?3:20},(_,i)=>entry('v'+(cursor?i+20:i))),next_cursor:cursor?null:'entries-next'}:{groups:[group],next_cursor:null};},...overrides};
 const c=new SearchController(api,{storage:null,uuid:()=> 'unused'});c.state.status=free;return {c,calls,api};
}
test('empty groups show empty history instead of success or search failure',async()=>{
 const {c}=setup({history:async()=>({groups:[],next_cursor:null})});await c.showHistory();assert.equal(c.state.page,'history');assert.match(historyMarkup(c.state.history),/История пока пуста/);
});
test('group entries paginate independently and root deleted keeps all variants',async()=>{
 const {c,calls}=setup();await c.showHistory();await c.loadHistory('root');assert.equal(c.state.history.items.length,20);assert.match(historyMarkup(c.state.history),/Исходная проверка удалена/);
 await c.loadHistory('root',true);assert.equal(c.state.history.items.length,23);assert.equal(c.state.history.nextItems,null);assert.deepEqual(calls.at(-1),['root','entries-next']);assert.match(historyMarkup(c.state.history),/data-history-check="v22"/);
});
test('failed next page retains loaded entries and retry cursor',async()=>{
 const {c,api}=setup();await c.showHistory();await c.loadHistory('root');api.history=async()=>{throw Error('offline');};await c.loadHistory('root',true);assert.equal(c.state.history.items.length,20);assert.equal(c.state.history.nextItems,'entries-next');assert.match(historyMarkup(c.state.history),/role="alert"/);assert.doesNotMatch(historyMarkup(c.state.history),/История пока пуста/);
});
test('opening stored record restores own photo/control and never invokes computations',async()=>{
 const {c}=setup();c.state.file={name:'draft.png'};c.state.fileCheckId='variant';c.state.control='draft control';await c.showHistory();await c.openHistory('variant');assert.equal(c.state.page,'search');assert.equal(c.state.check.id,'variant');assert.equal(c.state.fromHistory,true);
 const photo=displayPhoto(c.state,'blob:draft');assert.equal(photo.url,'/api/photo_check/variant/assets/saved');assert.equal(photo.control,'118');assert.equal(photo.readOnly,true);assert.equal(c.canSubmit,false);assert.equal(c.state.control,'draft control');assert.equal(c.state.check.query.regions[1].enabled,false);
});
test('deleted check read error stays in history with an explanation',async()=>{
 const {c}=setup({check:async()=>{throw Object.assign(Error('missing'),{code:'NOT_FOUND'});}});await c.showHistory();await c.openHistory('gone');assert.equal(c.state.page,'history');assert.match(c.state.history.error,/недоступна|удалена/);
});
test('busy blocks navigation and a late history response cannot unlock the app',async()=>{
 let release;const {c,calls}=setup({history:async()=>new Promise(r=>release=r)});const pending=c.showHistory();c.state.status={...free,ui_locked:true,can_start:false};release({groups:[group],next_cursor:null});await pending;assert.equal(c.locked,true);await c.openHistory('other');assert.equal(c.state.check,null);
});
test('history markup labels errors and interrupted outcomes and missing thumbnail',()=>{
 const html=historyMarkup({group,rootId:'root',items:[{...entry('failed'),state:'FAILED',outcome:'TIMEOUT'},{...entry('interrupted'),state:'INTERRUPTED',outcome:'RESTART_INTERRUPTED'}],groupLoaded:true,loaded:true,loading:false,error:'',nextItems:null});assert.match(html,/TIMEOUT/);assert.match(html,/RESTART_INTERRUPTED/);assert.match(html,/Изображение недоступно/);assert.doesNotMatch(html,/Проверка завершена/);
});
test('history API uses GET with scoped cursor and limit only',async()=>{
 const calls=[];const api=createAPI(async(url,options)=>{calls.push([url,options]);return new Response('{}');});await api.history('root with space','opaque+token',20);const url=new URL(calls[0][0],'http://127.0.0.1');assert.equal(url.pathname,'/api/photo_check');assert.equal(url.searchParams.get('root_photo_check_id'),'root with space');assert.equal(url.searchParams.get('cursor'),'opaque+token');assert.equal(url.searchParams.get('limit'),'20');assert.equal(calls[0][1].method,undefined);
});

test('explicit Search navigation cancels a slow history open',async()=>{
 let release;const {c}=setup({check:async()=>new Promise(r=>release=r)});await c.showHistory();const opening=c.openHistory('slow');c.showSearch();release(record('slow'));await opening;assert.equal(c.state.check,null);assert.equal(c.state.fromHistory,false);assert.equal(c.state.savedId,null);
});
test('poll during history open does not reload the previously selected check',async()=>{
 let release;const reads=[];const {c}=setup({check:async id=>{reads.push(id);return id==='new'?new Promise(r=>release=r):record(id);}});c.state.savedId='old';await c.showHistory();const opening=c.openHistory('new');await c.refresh();release(record('new'));await opening;assert.deepEqual(reads,['new']);assert.equal(c.state.check.id,'new');
});
test('reload restores the saved-check view and its conditions',async()=>{
 const saved=new Map();const storage={getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v)};
 const {api}=setup();const c=new SearchController(api,{storage});c.state.status=free;await c.showHistory();await c.openHistory('chosen');const restored=new SearchController(api,{storage});await restored.refresh();assert.equal(restored.state.fromHistory,true);assert.equal(restored.state.check.id,'chosen');assert.equal(displayPhoto(restored.state,null).control,'118');
});
