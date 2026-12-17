import {test} from 'node:test';
import assert from 'node:assert/strict';
import {values} from '../src/product_search/web/static/lens/values.mjs';
test('invalid article never silently removes an annotation',()=>{
 assert.equal(typeof values.target,'function','article parsing missing');
 assert.equal(values.target('',{'1':{sku:'DEMO-001'}}),null);
 assert.equal(values.target('DEMO-001',{'1':{sku:'DEMO-001'}}),1);
 assert.throws(()=>values.target('typo',{'1':{sku:'DEMO-001'}}),/Артикул/);
 assert.throws(()=>values.target('NaN',{}),/Артикул/);
});
test('unknown target never displays a miss',()=>{
 assert.equal(typeof values.evaluation,'function','evaluation text missing');
 assert.equal(values.evaluation(null,null),'Не оценивается: правильный товар не указан');
 assert.equal(values.evaluation(12,12),'Место 12 · промах');
 assert.equal(values.evaluation(1,1),'Место 1 · попадание');
});
test('technical failure is excluded even with known target',()=>{
 assert.equal(values.evaluation(12,null,'TECHNICAL'),'Исключено: технический отказ');
 assert.equal(values.evaluation(12,null,'PHOTO_REFUSED'),'Позиция неизвестна · промах');
});
test('cloud composition uploads directly then confirms, never PUTs file through API',async()=>{
 assert.equal(typeof values.upload,'function','signed UI transfer missing');
 const calls=[];
 const api=async(path,method,body)=>{calls.push({path,method,body});if(path.endsWith('/upload'))return {post:{url:'https://synthetic.invalid/upload',fields:{key:'scoped'}}};return {id:'check',state:'QUEUED'};};
 const fetcher=async(url,options)=>{assert.equal(url,'https://synthetic.invalid/upload');assert.equal(options.credentials,'omit');assert.ok(options.body instanceof FormData);return {ok:true,headers:new Headers({'x-amz-version-id':'r1'})};};
 const result=await values.upload(new File(['abc'],'fake.png',{type:'image/png'}),'check','key',{mode:'signed',storageOrigin:'https://synthetic.invalid',api,fetcher});
 assert.equal(result.state,'QUEUED');assert.deepEqual(calls.map(c=>c.path),['/checks/check/upload','/checks/check/confirm-upload']);
 assert.equal(calls[0].body.sha,'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
 assert.equal(calls[1].body.version,'r1');
});
test('local labels use catalog IDs and large photos fit the decoder',()=>{
 assert.equal(values.target('17',{'17':{sku:null}}),17);
 assert.throws(()=>values.target('18',{'17':{sku:null}}));
 assert.deepEqual(values.fit(800,600),[800,600]);
 const [w,h]=values.fit(4032,3024);
 assert.ok(w*h<=2359296 && Math.abs(w/h-4/3)<0.002);
});
