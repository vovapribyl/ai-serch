import test from 'node:test';
import assert from 'node:assert/strict';
import {SearchController,historyMarkup} from '../src/product_search/web/static/stand/app.js';
import {createAPI} from '../src/product_search/web/static/stand/api.js';
const free={ready:true,can_start:true,ui_locked:false};
const group={root_photo_check_id:'root',root_deleted:true,check_count:1,latest_created_at:'2026-10-23T10:00:00Z'};
function fixture(overrides={}){
 const calls=[];const data=new Map();const storage={getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v)};
 const api={status:async()=>free,history:async root=>{calls.push(['history',root]);return root?{group,items:[],next_cursor:null}:{groups:[group],next_cursor:null};},remove:async id=>{calls.push(['delete',id]);return null;},check:async()=>{throw Error('GET must not confirm delete');},...overrides};
 const c=new SearchController(api,{storage});c.state.status=free;return {c,calls,api,storage};
}
test('asking requires explicit confirmation and cancel sends no DELETE',async()=>{
 const {c,calls}=fixture();c.askDelete('one');assert.equal(c.state.deletion.id,'one');assert.equal(calls.length,0);c.cancelDelete();assert.equal(c.state.deletion,null);assert.equal(c.state.pendingDelete,null);
});
test('only204 clears selected check and refreshes the same group without deleting variants',async()=>{
 const {c,calls}=fixture();c.state.history.rootId='root';c.state.check={id:'one',state:'COMPLETED'};c.state.savedId='one';c.state.fromHistory=true;c.state.results={old:{}};c.askDelete('one');await c.confirmDelete();assert.equal(c.state.pendingDelete,null);assert.equal(c.state.check,null);assert.deepEqual(c.state.results,{});assert.equal(c.state.history.group.root_deleted,true);assert.deepEqual(calls,[['delete','one'],['history','root']]);
});
test('failed cleanup remains retryable after GET404 and reload using same id',async()=>{
 const sent=[];let attempt=0;const {c,api,storage}=fixture({remove:async id=>{sent.push(id);if(!attempt++)throw Object.assign(Error('failed'),{code:'DELETE_FAILED'});return null;}});
 c.askDelete('hidden');await c.confirmDelete();assert.equal(c.state.pendingDelete,'hidden');assert.match(c.state.deletion.error,/не завершено|не подтверждено/i);c.cancelDelete();
 const restored=new SearchController(api,{storage});restored.state.status=free;assert.equal(restored.state.pendingDelete,'hidden');restored.askDelete('hidden');await restored.confirmDelete();assert.deepEqual(sent,['hidden','hidden']);assert.equal(restored.state.pendingDelete,null);
});
test('BUSY does not delete or invent success; an already uncertain deletion stays pending',async()=>{
 const {c}=fixture({remove:async()=>{throw Object.assign(Error('busy'),{code:'BUSY',definite:true});}});c.state.pendingDelete='one';c.askDelete('one');await c.confirmDelete();assert.equal(c.state.pendingDelete,'one');assert.ok(c.state.deletion.error);
 c.state.status={...free,ui_locked:true,can_start:false};c.askDelete('other');assert.equal(c.state.deletion.id,'one');
});
test('double click during deletion sends one request and locks actions',async()=>{
 let release;const sent=[];const {c}=fixture({remove:async id=>{sent.push(id);return new Promise(r=>release=r);}});c.askDelete('one');const first=c.confirmDelete();assert.equal(c.locked,true);await c.confirmDelete();assert.equal(sent.length,1);release(null);await first;assert.equal(c.locked,false);
});
test('deleted last entry falls back to group list after confirmed204',async()=>{
 const {c,calls}=fixture({history:async root=>{calls.push(['history',root]);if(root)throw Object.assign(Error('gone'),{code:'NOT_FOUND'});return {groups:[],next_cursor:null};}});c.state.history.rootId='last';c.askDelete('one');await c.confirmDelete();assert.equal(c.state.history.rootId,null);assert.match(historyMarkup(c.state.history),/История пока пуста/);
});
test('HTTP deletion accepts empty204 only;200 or GET404 is never cleanup confirmation',async()=>{
 let sent;const api=createAPI(async(url,options)=>{sent={url,options};return new Response(null,{status:204});});assert.equal(await api.remove('selected'),null);assert.equal(sent.options.method,'DELETE');assert.equal(sent.url,'/api/photo_check/selected');
 const wrong=createAPI(async()=>new Response('{}',{status:200}));await assert.rejects(wrong.remove('selected'));
});
