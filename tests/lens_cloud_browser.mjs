import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {homedir} from 'node:os';
const require=createRequire(import.meta.url),{chromium}=require(process.env.LENS_PLAYWRIGHT_MODULE||homedir()+'/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const login='browser-'+randomBytes(4).toString('hex'),password=randomBytes(18).toString('hex');
const server=spawn('.venv/bin/python',['-m','tests.support.lens_cloud_browser'],{env:{...process.env,PYTHONPATH:'src:.',LENS_BROWSER_LOGIN:login,LENS_BROWSER_PASSWORD:password},stdio:['ignore','ignore','pipe']});
let browser;const deadline=setTimeout(()=>{server.kill('SIGKILL');process.exit(2)},55000);
try{
 for(let i=0;i<60;i++){try{if((await fetch('http://127.0.0.1:18095/')).ok)break;}catch{}await new Promise(r=>setTimeout(r,150));}
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});const page=await browser.newPage({viewport:{width:1450,height:1000}});const errors=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requests.push([r.method(),r.url()]));
 if(process.env.LENS_TEST_OLD_UPLOAD==='1')await page.route('**/static/app.js',async route=>{const response=await route.fetch();const original=await response.text();const mutated=original.replace("if(record.state==='UPLOADING'){","{");if(mutated===original)throw Error('missing regression mutation target');await route.fulfill({response,body:mutated});});
 await page.goto('http://127.0.0.1:18095/');await page.locator('#login [name=login]').fill(login);await page.locator('#login [name=password]').fill(password);await page.locator('#login button').click();await page.locator('#workspace').waitFor({state:'visible'});
 const png=await page.evaluate(async()=>{const image=new Image();image.src='/api/demo-atlas';await image.decode();const c=document.createElement('canvas');c.width=c.height=300;c.getContext('2d').drawImage(image,0,0,image.width/4,image.height/3,0,0,300,300);return c.toDataURL().split(',')[1]});
 await page.locator('#photo').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});await page.locator('#find').click();await page.waitForFunction(()=>document.querySelectorAll('#results .card').length===10);
 if(requests.some(([method,url])=>method==='PUT'&&url.includes('/photo')))throw Error('cloud browser used direct API PUT');
 if(!requests.some(([method,url])=>method==='POST'&&url.endsWith('/storage/write')))throw Error('missing signed object upload');
 await page.locator('[data-page=history]').click();await page.locator('#history article').first().getByRole('button',{name:'Открыть',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#preview').src.includes('/storage/read/')&&document.querySelector('#preview').complete&&document.querySelector('#preview').naturalWidth===300);
 if(!(await page.locator('#preview').getAttribute('src')).includes('/storage/read/'))throw Error('history bypassed signed file route');
 // Lose only the confirmation response after the object and check have been accepted.
 await page.locator('#photo').setInputFiles({name:'second-synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
 let drop=true;await page.route('**/api/checks/*/confirm-upload',async route=>{if(drop){drop=false;await route.fetch();await route.abort();}else await route.continue();});
 await page.locator('#find').click();await page.waitForFunction(()=>!document.querySelector('#find').disabled);
 await page.locator('#find').click();await page.waitForFunction(()=>!document.querySelector('#find').disabled);
 await page.waitForFunction(()=>document.querySelectorAll('#results .card').length===10);
 const count=await page.evaluate(async()=> (await (await fetch('/api/history')).json()).length);
 if(count!==2)throw Error('lost signed confirmation created duplicate: '+count);
 if((await page.locator('#notice').textContent()).includes('UPLOAD_CLOSED'))throw Error('confirmed intention tried to reopen upload');
 await page.unroute('**/api/checks/*/confirm-upload');
 if(errors.length)throw Error(errors.join(';'));
 await page.screenshot({path:'outputs/lens-implementation/cloud.png',fullPage:true});
 console.log(JSON.stringify({pass:true,checks:['signed-post','confirm-upload','no-api-photo-PUT','owner-file-URL','CSP-compatible-preview','lost-confirmation-opens-prior-check'],errors}));
}finally{clearTimeout(deadline);if(browser)await browser.close();server.kill('SIGTERM');await new Promise(resolve=>{if(server.exitCode!==null)resolve();else{server.once('exit',resolve);setTimeout(()=>{server.kill('SIGKILL');resolve()},1500)}});}
