// Bounded synthetic browser acceptance. No Docker, DB, cloud, ML or source photos.
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {mkdir} from 'node:fs/promises';
import {homedir} from 'node:os';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.LENS_PLAYWRIGHT_MODULE||homedir()+'/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const password=randomBytes(18).toString('hex'),login='browser-'+randomBytes(4).toString('hex');
const server=spawn('.venv/bin/python',['-c',`import os,uvicorn\nfrom product_search.infrastructure.lens_demo import create_demo\nfrom product_search.web.lens import create_lens_app\nuvicorn.run(create_lens_app(create_demo(os.environ['LENS_BROWSER_LOGIN'],os.environ['LENS_BROWSER_PASSWORD']),secure=False),host='127.0.0.1',port=18094,access_log=False)`],{env:{...process.env,PYTHONPATH:'src',LENS_BROWSER_LOGIN:login,LENS_BROWSER_PASSWORD:password},stdio:['ignore','ignore','pipe']});
let browser;const failures=[];const deadline=setTimeout(()=>{server.kill('SIGKILL');process.exit(2)},55000);
try{
 for(let i=0;i<60;i++){try{if((await fetch('http://127.0.0.1:18094/')).ok)break;}catch{}await new Promise(r=>setTimeout(r,150));}
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1450,height:1000}});
 page.on('pageerror',e=>failures.push(e.message));
 await page.addInitScript(()=>{window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>window.cspViolations.push(e.blockedURI));});
 if(process.env.LENS_UI_STAGE){
  const {resolve}=await import('node:path');
  for(const name of ['app.js','style.css'])await page.route('**/static/'+name,route=>route.fulfill({path:resolve(process.env.LENS_UI_STAGE,name)}));
  await page.route('http://127.0.0.1:18094/',route=>route.fulfill({path:resolve(process.env.LENS_UI_STAGE,'index.html'),contentType:'text/html'}));
 }
 await page.goto('http://127.0.0.1:18094');
 await page.locator('#login [name=login]').fill(login);await page.locator('#login [name=password]').fill(password);await page.locator('#login button').click();
 await page.locator('#workspace').waitFor({state:'visible'});
 if(!await page.locator('#synthetic').isVisible())throw Error('missing synthetic banner');
 if(await page.locator('#photo-name').textContent()!==''||await page.locator('.file-button').textContent()!=='Выберите фото')throw Error('Empty upload copy incorrect');
 if(await page.locator('[data-page=stats]').count())throw Error('Statistics menu still present');
 const formStyle=await page.evaluate(()=>{
  const file=getComputedStyle(document.querySelector('#photo'));
  const select=document.querySelector('#method');const label=getComputedStyle(select.parentElement);
  return {padding:file.padding,border:file.borderWidth,weight:getComputedStyle(select).fontWeight,labelWeight:label.fontWeight,
   menuGap:getComputedStyle(select).marginTop,arrow:getComputedStyle(select.parentElement,'::after').borderRightWidth,removed:!document.querySelector('aside h3')&&!document.querySelector('footer')&&!document.querySelector('aside').innerText.includes('Фото и результаты доступны')&&!document.querySelector('aside').innerText.includes('Загрузить или заменить фото')&&!document.querySelector('aside').innerText.includes('Большие фото'),accessible:document.querySelector('#photo').getAttribute('aria-label')};
 });
 await page.locator('#method').click();await page.keyboard.press('Escape');
 const clickOutline=await page.locator('#method').evaluate(e=>getComputedStyle(e).outlineStyle);
 await page.keyboard.press('Tab');await page.keyboard.press('Shift+Tab');
 const keyboardOutline=await page.locator('#method').evaluate(e=>getComputedStyle(e).outlineStyle);
 if(keyboardOutline!=='solid')throw Error('Keyboard focus missing');
 if(formStyle.padding!=='0px'||formStyle.border!=='0px'||formStyle.weight!=='400'||Number(formStyle.labelWeight)<550||!formStyle.removed||!formStyle.accessible||clickOutline!=='none'||formStyle.menuGap!=='6px'||parseFloat(formStyle.arrow)<=0)throw Error('Search form styling regression: '+JSON.stringify({formStyle,clickOutline}));

 const initial=await page.evaluate(()=>({
  blank:!document.querySelector('.out').innerText.trim(),
  label:document.querySelector('#method').parentElement.firstChild.textContent.trim(),
  clean:!document.querySelector('#local-session')&&!document.querySelector('aside').textContent.includes('Ожидаемый артикул')
 }));
 // Generate a new synthetic PNG in the browser, without opening any source photo.
 const png=await page.evaluate(async()=>{const image=new Image();image.src='/api/demo-atlas';await image.decode();const c=document.createElement('canvas');c.width=c.height=300;c.getContext('2d').drawImage(image,0,0,image.width/4,image.height/3,0,0,300,300);return c.toDataURL().split(',')[1]});
 await page.locator('#photo').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 if(await page.locator('#photo-name').textContent()!=='synthetic.png'||await page.locator('.file-button').textContent()!=='Замените фото')throw Error('Selected filename missing');
 await page.locator('#photo').setInputFiles([]);
 if(await page.locator('.file-button').textContent()!=='Выберите фото'||await page.locator('#photo-name').textContent()!=='')throw Error('Cleared photo copy incorrect');
 await page.locator('#photo').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 const earlyLabels=[];
 let releaseUpload;
 const hold=new Promise(resolve=>{releaseUpload=resolve;});
 await page.route('**/api/checks/*/photo?key=*',async route=>{await hold;await route.continue();},{times:1});
 const stages=['QUEUED','PROCESSING'];
 await page.route('**/api/history',async route=>{
  const response=await route.fetch(), data=await response.json();
  if(stages.length&&data.length)data[0]={...data[0],state:stages.shift(),outcomes:{}};
  await route.fulfill({response,json:data});
 },{times:2});
 await page.locator('#find').click();
 for(const status of ['Ожидание фотографии','Ожидание вычислителя','Обработка']){
  await page.waitForFunction(value=>document.querySelector('#status').textContent===value,status);
  if(await page.locator('#results .annotation, #results .target-action').count())earlyLabels.push(status);
  const progress=await page.evaluate(()=>{
   const dialog=document.querySelector('#search-progress:modal');
   return !!dialog&&dialog.innerText.includes('Идёт поиск')&&
    getComputedStyle(dialog,'::backdrop').backgroundColor!=='rgba(0, 0, 0, 0)'&&
    dialog.getAnimations({subtree:true}).some(a=>a.playState==='running')&&
    !document.querySelector('#results').textContent.trim();
  });
  if(!progress)throw Error('Missing modal progress during '+status);
  if(status==='Обработка'){
   await page.click('#minimize-progress');
   await page.click('[data-page=compare]');
   if(await page.locator('.out').innerText())throw Error('processing state leaked into comparison');
   await page.click('[data-page=search]');
   if(await page.locator('#status').textContent()!==status)throw Error('processing status lost');
   await page.click('#show-progress');
  }
  releaseUpload();
 }
 await page.waitForFunction(()=>document.querySelectorAll('#results .card').length===10);
 if(await page.locator('#search-progress').isVisible())throw Error('progress still open after completion');
 const columns=await page.locator('#results .grid').evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length);
 const spacing={};
 if(await page.locator('#status').isVisible()||await page.locator('#results .annotation, #results .target-action').count())throw Error('finished status or annotation still visible');
 if(columns!==5)throw Error('expected desktop grid of five columns');
 await mkdir('outputs/lens-implementation',{recursive:true});await page.screenshot({path:'outputs/lens-implementation/search.png',fullPage:true});
 await page.locator('#results .card').first().click();await page.locator('#modal').waitFor({state:'visible'});
 if(await page.locator('#modal-body .btn').count())throw Error('label actions still present in product details');
 await page.locator('#modal button').first().click();
 await page.click('[data-page=compare]');
 const separate=await page.evaluate(()=>!document.querySelector('.out').innerText.trim()&&document.querySelector('#photo').files.length===1);
 await page.click('[data-page=search]');
 const returned=await page.locator('#results .card').count();
 if(await page.locator('[data-page=stats]').count())throw Error('Statistics menu still present');
 await page.locator('[data-page=compare]').click();await page.locator('#find').click();await page.waitForFunction(()=>document.querySelectorAll('#results .card').length===20);
 if(await page.locator('#status').isVisible()||await page.locator('.annotation, .target-action').count())throw Error('comparison annotation or completion status visible');
 const arrows=await page.locator('#search .select-field').evaluateAll(labels=>labels.every(l=>parseFloat(getComputedStyle(l,'::after').borderRightWidth)>0&&getComputedStyle(l,'::after').content==='""'));
 if(!arrows||await page.evaluate(()=>window.cspViolations.length))throw Error('Dropdown arrows missing or blocked by CSP');
 Object.assign(spacing,await page.evaluate(()=>{
  const [a,b]=[...document.querySelectorAll('.comparison section')].map(e=>e.getBoundingClientRect());
  return {methods:b.left-a.right,cards:parseFloat(getComputedStyle(document.querySelector('.comparison .grid')).columnGap),labelled:document.querySelectorAll('.annotation p').length};
 }));
 console.log(spacing);
 if(spacing.methods<2*spacing.cards||spacing.labelled!==0)throw Error('Lens result spacing or annotation regression');
 await mkdir('outputs/lens-implementation',{recursive:true});await page.screenshot({path:'outputs/lens-implementation/comparison.png',fullPage:true});
 await page.locator('[data-page=history]').click();await page.waitForFunction(()=>document.querySelectorAll('#history article').length===2);
 const historyGap=await page.locator('#history article').evaluateAll(nodes=>nodes[1].getBoundingClientRect().top-nodes[0].getBoundingClientRect().bottom);
 console.log({historyGap,earlyLabels});
 if(historyGap<16||earlyLabels.length)throw Error('History spacing or premature annotation');
 const thumbs=await page.locator('#history article img').count();
 console.log({initial,separate,returned,thumbs});
 if(!initial.blank||!initial.clean||initial.label!=='Метод поиска'||!separate||returned!==10||thumbs!==2)throw Error('tab, copy or history regression');
 await page.waitForFunction(()=>[...document.querySelectorAll('#history article img')].every(i=>i.naturalWidth>0));
 await page.click('[data-page=search]');
 if(await page.locator('#results .card').count()!==10)throw Error('comparison leaked into search');
 await page.click('[data-page=compare]');
 if(await page.locator('#results .card').count()!==20)throw Error('comparison lost');
 await page.click('[data-page=history]');
 // Opening a different history entry must detach the previously selected local file.
 await page.locator('#history article').first().getByRole('button',{name:'Открыть',exact:true}).click();
 if(await page.locator('.file-button').textContent()!=='Замените фото')throw Error('History photo should offer replacement');
 if(await page.locator('#photo').evaluate(e=>e.files.length)!==0||await page.locator('#photo-name').textContent()!=='')throw Error('history retained unrelated local file or filename');
 await page.locator('#photo').setInputFiles({name:'retry.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 let drop=true;await page.route('**/api/checks/*/photo?key=*',async route=>{if(drop){drop=false;await route.fetch();await route.abort();}else await route.continue();});
 await page.locator('#find').click();await page.waitForFunction(()=>!document.querySelector('#find').disabled);
 if(await page.locator('#search-progress').isVisible())throw Error('progress stuck after upload');
 await page.locator('#find').click();await page.waitForFunction(()=>!document.querySelector('#find').disabled);
 if(await page.locator('#search-progress').isVisible())throw Error('progress stuck after upload');
 const count=await page.evaluate(async()=> (await (await fetch('/api/history')).json()).length);
 if(count!==3)throw Error('network retry created a duplicate check: '+count);
 await page.unroute('**/api/checks/*/photo?key=*');
 await page.locator('#photo').setInputFiles({name:'unrelated-draft.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 await page.locator('[data-page=history]').click();
 let dropRepeat=true;await page.route('**/api/checks',async route=>{if(dropRepeat&&route.request().method()==='POST'){dropRepeat=false;await route.fetch();await route.abort();}else await route.continue();});
 await page.locator('#history article').first().getByRole('button',{name:'Повторить с выбранным методом',exact:true}).click();
 await page.waitForTimeout(100);
 await page.locator('#history article').first().getByRole('button',{name:'Повторить с выбранным методом',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#search-page').hidden);
 const repeatRows=await page.evaluate(async()=>await (await fetch('/api/history')).json());
 if(repeatRows.length!==4)throw Error('history repeat lost its intention and created duplicate: '+repeatRows.length);
 if(await page.locator('#photo').evaluate(e=>e.files.length)!==0)throw Error('repeat retained unrelated local draft file');
 const newest=repeatRows[repeatRows.length-1];
 if(!(await page.locator('#preview').getAttribute('src')).includes(newest.id))throw Error('repeat showed unrelated draft preview');
 await page.unroute('**/api/checks');
 const navLayout=await page.evaluate(()=>{
  const side=document.querySelector('#sidebar').getBoundingClientRect(),main=document.querySelector('main').getBoundingClientRect();
  const buttons=[...document.querySelectorAll('#nav button')].map(b=>b.getBoundingClientRect());
  return side.right<=main.left&&buttons.every((b,i)=>!i||b.top>=buttons[i-1].bottom);
 });
 if(!navLayout)throw Error('Sidebar overlaps content or is not vertical');
 await page.locator('[data-page=search]').focus();
 for(const width of [1600,1440,1024,768,390]){
  await page.setViewportSize({width,height:1000});
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('sidebar overflow '+width);
 }
 await page.waitForFunction(()=>document.activeElement===document.querySelector('#open-menu'));
 await page.locator('#open-menu').click();
 if(!await page.locator('#content').evaluate(e=>e.inert))throw Error('drawer did not isolate content');
 await page.locator('#logout').focus();await page.keyboard.press('Tab');
 if(await page.evaluate(()=>document.activeElement.dataset.page)!=='search')throw Error('drawer keyboard focus escaped');
 await page.keyboard.press('Escape');
 if(await page.locator('#open-menu').getAttribute('aria-expanded')!=='false'||!await page.locator('#open-menu').evaluate(e=>e===document.activeElement))throw Error('drawer escape failed');
 await page.locator('#open-menu').click();await page.locator('[data-page=history]').click();
 if(await page.locator('#content').evaluate(e=>e.inert)||await page.locator('#open-menu').getAttribute('aria-expanded')!=='false')throw Error('drawer navigation did not close');
 await page.locator('#open-menu').click();await page.locator('#scrim').click({position:{x:350,y:300}});
 if(await page.locator('#open-menu').getAttribute('aria-expanded')!=='false')throw Error('drawer scrim failed');
 await page.locator('#open-menu').click();await page.setViewportSize({width:1450,height:1000});
 await page.waitForFunction(()=>!document.querySelector('#content').inert);
 await page.locator('[data-page=search]').click();
 await page.screenshot({path:'outputs/lens-implementation/sidebar.png',fullPage:true});
 const ordinary='viewer-'+randomBytes(3).toString('hex');
 await page.evaluate(async({login,password})=>{const me=await(await fetch('/api/me')).json();const r=await fetch('/api/users',{method:'POST',headers:{'content-type':'application/json','x-csrf-token':me.csrf},body:JSON.stringify({login,password})});if(!r.ok)throw Error('create user failed');},{login:ordinary,password});
 await page.locator('#logout').click();await page.locator('#login').waitFor({state:'visible'});await page.locator('#login [name=login]').fill(ordinary);await page.locator('#login [name=password]').fill(password);await page.locator('#login button').click();await page.locator('#workspace').waitFor({state:'visible'});
 if(await page.locator('[data-page=stats]').count())throw Error('ordinary user sees stats');
 if(await page.evaluate(async()=> (await fetch('/api/stats')).status)!==403)throw Error('ordinary direct stats access');
 await page.route('**/api/checks/*/photo?key=*',async route=>{
  const response=await route.fetch();
  await route.fulfill({response,json:{...await response.json(),state:'QUEUED',outcomes:{}}});
 },{times:1});
 await page.route('**/api/history',route=>route.abort(),{times:1});
 await page.locator('#photo').setInputFiles({name:'reconnect.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 await page.click('#find');
 await page.waitForFunction(()=>document.querySelectorAll('#results .card').length===10,null,{timeout:6500});
 if(await page.locator('#search-progress').isVisible())throw Error('recovery left modal open');
 if(failures.length)throw Error(failures.join(';'));
 console.log(JSON.stringify({pass:true,checks:['login','synthetic-banner','upload-without-target','ten-cards','five-columns','label','personal-stats','comparison20','history','create-user','logout','ordinary-stats-forbidden','history-clears-unrelated-file','network-retry-same-intention','history-repeat-preview','history-repeat-network-recovery'],browserErrors:failures}));
}finally{clearTimeout(deadline);if(browser)await browser.close();server.kill('SIGTERM');await new Promise(resolve=>{if(server.exitCode!==null)resolve();else{server.once('exit',resolve);setTimeout(()=>{server.kill('SIGKILL');resolve()},1500)}});}
