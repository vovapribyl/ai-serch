import {values} from './values.mjs';
document.addEventListener('keydown',e=>{if(e.key==='Tab')document.body.classList.add('keyboard-navigation');});
document.addEventListener('pointerdown',()=>document.body.classList.remove('keyboard-navigation'));
let csrf='',admin=false,cards={},rows=[],active=null,page='search',previewURL='',timer,synthetic=false,pending=false,intent=null;
const selections=new Map();
function remember(record){
 const tab=record.methods.length===2?'compare':'search';
 selections.set(tab,record);
 if(page===tab)active=record;
}
const repeatIntents=new Map();
let local=false;
let uploadMode='direct',storageOrigin=null;
async function photoURL(id){if(uploadMode!=='signed')return '/api/checks/'+id+'/photo';const result=await api('/checks/'+id+'/file');if(new URL(result.url).origin!==storageOrigin)throw Error('Недоверенный адрес хранилища');return result.url;}
const el=id=>document.getElementById(id);
const mobileMenu=matchMedia('(max-width:760px)');
let lastFocused=null;
document.addEventListener('focusin',e=>{lastFocused=e.target;});
document.addEventListener('pointerdown',e=>{if(!el('sidebar').contains(e.target)&&!el('mobile-bar').contains(e.target))lastFocused=null;});
function setMenu(open,{restore=false}={}){
 const expanded=open&&mobileMenu.matches;
 el('sidebar').classList.toggle('open',expanded);
 el('scrim').classList.toggle('open',expanded);
 el('open-menu').setAttribute('aria-expanded',String(expanded));
 el('content').inert=expanded;
 if(expanded)(el('nav').querySelector('[aria-current="page"]')||el('nav').querySelector('button')).focus();
 else if(restore)el('open-menu').focus();
}
el('open-menu').onclick=()=>setMenu(true);
el('scrim').onclick=()=>setMenu(false,{restore:true});
mobileMenu.addEventListener('change',()=>{
 const focused=document.activeElement===document.body?lastFocused:document.activeElement;
 const hiddenFocus=mobileMenu.matches?el('sidebar').contains(focused):el('mobile-bar').contains(focused);
 setMenu(false);
 if(hiddenFocus){if(mobileMenu.matches)el('open-menu').focus();else (el('nav').querySelector('[aria-current="page"]')||el('content')).focus();}
});
document.addEventListener('keydown',e=>{
 if(!el('sidebar').classList.contains('open'))return;
 if(e.key==='Escape'){e.preventDefault();setMenu(false,{restore:true});}
 if(e.key==='Tab'){
  const buttons=[...el('sidebar').querySelectorAll('button')].filter(b=>!b.hidden);
  const first=buttons[0],last=buttons.at(-1);
  if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
  else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
 }
});
const names={smart:'Умный поиск',fragment:'По фрагменту',nails:'По ногтям'};
const states={NO_RESULT:'Не удалось обработать фото. Загрузите другое фото',FAILED:'Технический сбой. Повторите позднее',QUEUED:'Ожидание вычислителя',PROCESSING:'Обработка',SUCCEEDED:'Готово',UPLOADING:'Ожидание фотографии',EXPIRED:'Время ожидания истекло'};
const sources={fragment:'Фрагмент',nails:'Ногти',full:'Полное фото',rrf:'RRF','full-fallback':'Резерв · полное фото','adaptive-tail':'Адаптивный порядок'};
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function show(e){const value=e.message||e;el('notice').textContent=({UNAUTHORIZED:'Проверьте логин и пароль',INVALID_PHOTO:'Не удалось прочитать фото. Выберите другой файл',INPUT_NOT_AUTHORIZED:'Этот снимок не входит в разрешённый локальный запуск',EXECUTION_WINDOW_CONSUMED:'Контрольный запуск уже выполнен. Результат доступен в истории',EXECUTION_NOT_AUTHORIZED:'Для нового локального расчёта требуется действующий допуск'})[value]||value;}
function button(text,action,cls='btn'){const b=node('button',text,cls);b.type='button';b.onclick=()=>Promise.resolve(action()).catch(show);return b;}
async function api(path,method='GET',body){const r=await fetch('/api'+path,{method,headers:{'x-csrf-token':csrf,...(body instanceof File?{}:{'content-type':'application/json'})},body:body===undefined?undefined:body instanceof File?body:JSON.stringify(body)});const b=await r.json();if(!r.ok)throw Error(b.error||'Ошибка запроса');return b;}
function image(p){const n=node('span',p?'Изображение товара недоступно':'Фото недоступно','pic placeholder');if(synthetic&&p){n.textContent='';n.className='pic demo-pic demo-pic-'+(p%12);}else if(p&&cards[p]?.thumbnail){const url=new URL(cards[p].thumbnail,location.href);if(url.origin===location.origin&&url.pathname.startsWith('/api/catalog/')){n.textContent='';n.className='pic';const img=node('img');img.alt='Товар '+p;img.src=url.href;img.onerror=()=>{n.className='pic placeholder';n.textContent='Изображение товара недоступно';};n.append(img);}}return n;}
async function detail(c,method,p,rank){const card=(c.cards||cards)[p]||{};el('modal-title').textContent=card.sku||'ID '+p;const body=el('modal-body');body.replaceChildren();const two=node('div',undefined,'two pad'),query=node('div'),product=node('div');query.append(node('small','Запрос'));if(c.id){const img=node('img');img.src=await photoURL(c.id);img.alt='Запрос';query.append(img);}else query.append(image(null));product.append(node('small','Товар · место '+rank),image(p));two.append(query,product);body.append(two,node('h2',card.title||'ID '+p),node('p',names[method]+' · '+(sources[c.outcomes[method].sources?.[p]]||'Источник: '+names[method])));el('modal').showModal();}
const progressDialog=el('search-progress');
const stages={UPLOADING:'Загружаем фотографию',QUEUED:'Ожидаем начала обработки',PROCESSING:'Ищем похожие товары'};
const minimized=new Set();
function minimizeProgress(){
 if(active)minimized.add(active.id);
 progressDialog.close();
 el('show-progress').hidden=false;
}
el('minimize-progress').onclick=minimizeProgress;
progressDialog.oncancel=e=>{e.preventDefault();minimizeProgress();};
el('show-progress').onclick=()=>{if(active){minimized.delete(active.id);renderResults();}};
function syncProgress(){
 const stage=active&&stages[active.state];
 const waiting=!!stage&&(active.state!=='UPLOADING'||pending);
 const folded=waiting&&minimized.has(active.id);
 el('show-progress').hidden=!folded;
 el('status').hidden=(waiting&&!folded)||active?.state==='SUCCEEDED';
 if(!waiting||folded){
  if(progressDialog.open)progressDialog.close();
 }else{
  if(el('progress-stage').textContent!==stage)el('progress-stage').textContent=stage;
  if(!progressDialog.open)progressDialog.showModal();
 }
 return waiting;
}
function renderResults(){const waiting=syncProgress();const out=el('results');out.replaceChildren();out.className=active?.methods.length===2?'two comparison':'';if(!active){el('status').textContent='';return;}el('status').textContent=active.state==='SUCCEEDED'?'':states[active.state]||active.state;if(waiting)return;for(const method of active.methods){const side=node('section'),r=active.outcomes[method];side.append(node('h3',names[method], 'section-head'));if(r?.order){const grid=node('div',undefined,'grid');r.order.slice(0,10).forEach((p,i)=>{const card=(active.cards||cards)[p]||{},b=button('',()=>detail(active,method,p,i+1),'card'),visual=image(p);visual.append(node('span',String(i+1),'rank'));const meta=node('span',card.sku||'ID '+p,'meta');if(card.source_row)meta.append(node('small','Строка Excel '+card.source_row));meta.append(node('small',sources[r.sources?.[p]]||names[method]));b.append(visual,meta);grid.append(b);});side.append(grid);}else side.append(node('p',r?.error==='PHOTO_REFUSED'?'Не удалось обработать фото. Загрузите другое фото':r?.error==='RESOURCE_STOP'?'На Mac недостаточно свободных ресурсов. Закройте тяжёлые приложения и повторите поиск.':r?.error?'Метод недоступен: '+r.error:states[active.state], 'box'));out.append(side);} }
const disconnected='Связь прервалась. Обновляем статус поиска…';
async function refresh(){rows=await api('/history');
if(el('notice').textContent===disconnected)show('');
for(const [tab,record] of selections){
 const updated=rows.find(c=>c.id===record.id);
 if(updated)selections.set(tab,updated);
 else if(!pending)selections.delete(tab);
}
active=selections.get(page)||null;
renderResults();
if(page==='history')renderHistory();}
async function selectRecord(record){
 selections.clear();remember(record);
 if(previewURL.startsWith('blob:'))URL.revokeObjectURL(previewURL);
 previewURL='';el('photo').value='';intent=null;
 el('preview').hidden=true;el('preview-empty').hidden=false;syncPhotoName();
 const url=await photoURL(record.id);
 if(![...selections.values()].some(c=>c.id===record.id))return;
 el('preview').src=url;
 el('preview').hidden=false;el('preview-empty').hidden=true;syncPhotoName();
 go(record.methods.length===2?'compare':'search');
}
async function repeat(record){
 const method=el('method').value,scope=record.group+':'+method;
 let draft=repeatIntents.get(scope);
 if(draft?.pending)return;
 if(!draft){draft={key:crypto.randomUUID(),pending:false};repeatIntents.set(scope,draft);}
 draft.pending=true;
 try{
  const result=await api('/checks','POST',{key:draft.key,methods:[method],group:record.group});
  await selectRecord(result);await refresh();repeatIntents.delete(scope);
 }finally{draft.pending=false;}
}
function renderHistory(){el('history').replaceChildren();if(!rows.length)el('history').append(node('p','Пока нет проверок','box'));for(const c of [...rows].reverse()){const row=node('article',undefined,'box history-row');
 const photo=node('img',undefined,'history-photo');
 photo.alt='Фото запроса';photo.loading='lazy';photo.decoding='async';
 photo.onerror=()=>{photo.hidden=true;};
 const info=node('div');
 row.append(photo,info);
 if(!['UPLOADING','EXPIRED'].includes(c.state)){
  photoURL(c.id).then(url=>{if(photo.isConnected)photo.src=url;}).catch(()=>{photo.hidden=true;});
 }else photo.hidden=true;
 info.append(node('h3',states[c.state]),node('p',c.methods.map(m=>names[m]).join(' · ')+' · '+new Date(c.created*1000).toLocaleString()));const actions=node('div',undefined,'actions');actions.append(button('Открыть',async()=>{await selectRecord(c);}),button('Повторить с выбранным методом',async()=>{await repeat(c);}),button('Удалить фото и все варианты',async()=>{const count=rows.filter(x=>x.group===c.group).length;if(confirm('Удалить фото и все варианты ('+count+')?')){await api('/checks/'+c.id,'DELETE');await refresh();}}));info.append(actions);el('history').append(row);}}
async function stats(){const data=await api('/stats');el('metrics').replaceChildren();el('metrics').append(node('p','Общая оцениваемая выборка: '+data.shared_n,'box'));if(!data.n)el('metrics').append(node('p','Нет данных','box'));for(const [method,m] of Object.entries(data.methods)){const box=node('article',undefined,'box metric');box.append(node('h3',method),node('b',m.accuracy===null?'Нет данных':Math.round(m.accuracy*100)+'%'),node('p','Попадания '+m.hits+' / '+m.n),node('small','Исключено: '+m.excluded));el('metrics').append(box);}}
function go(next){page=next;active=selections.get(page)||null;
 if(page==='history')renderHistory();
 el('search-page').hidden=!['search','compare'].includes(page);el('history-page').hidden=page!=='history';el('stats-page').hidden=page!=='stats';el('compare-label').hidden=page!=='compare';el('page-title').textContent={search:'Поиск по фотографии',compare:'Сравнение методов',history:'История проверок',stats:'Статистика проверок'}[page];for(const b of document.querySelectorAll('[data-page]')){b.classList.toggle('active',b.dataset.page===page);if(b.dataset.page===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}renderResults();if(page==='stats')stats().catch(show);}
async function prepareLocal(file){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('Выберите JPEG, PNG или WebP');
 const bitmap=await createImageBitmap(file);
 try{
  const [w,h]=values.fit(bitmap.width,bitmap.height);
  if(w===bitmap.width&&h===bitmap.height&&file.type!=='image/webp')return file;
  const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
  canvas.getContext('2d').drawImage(bitmap,0,0,w,h);
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
  if(!blob)throw Error('Не удалось подготовить фото');
  return new File([blob],'photo.png',{type:'image/png'});
 }finally{bitmap.close();}
}
async function ready(info){
 local=!!info.local_expiry;
 if(local){
  el('photo').accept='image/jpeg,image/png,image/webp';
  el('search').querySelector('.hint').textContent='JPEG, PNG или WebP до 20 МБ.';
 }
 el('sidebar').hidden=false;el('mobile-bar').hidden=false;document.body.classList.add('authenticated');el('user-role').textContent=info.admin?'Администратор':'Пользователь';
 csrf=info.csrf;admin=info.admin;cards=info.cards||{};synthetic=!!info.synthetic;uploadMode=info.upload_mode||'direct';storageOrigin=info.storage_origin;el('login').hidden=true;el('workspace').hidden=false;el('nav').hidden=false;el('logout').hidden=false;el('synthetic').hidden=!info.synthetic;await refresh();clearInterval(timer);timer=setInterval(()=>{if(!pending&&[...rows,...selections.values()].some(r=>['PROCESSING','QUEUED'].includes(r.state)))refresh().catch(e=>{if(progressDialog.open)minimizeProgress();show(disconnected);});},3000);}
function syncPhotoName(){const name=el('photo').files[0]?.name||'';el('photo-name').textContent=name;el('photo-name').title=name;const text=(name||!el('preview').hidden)?'Замените фото':'Выберите фото';document.querySelector('.file-button-text').textContent=text;el('photo').setAttribute('aria-label',text);}
el('photo').onchange=()=>{show('');intent=null;if(previewURL)URL.revokeObjectURL(previewURL);const file=el('photo').files[0];if(file){previewURL=URL.createObjectURL(file);el('preview').src=previewURL;el('preview').hidden=false;el('preview-empty').hidden=true;selections.clear();active=null;renderResults();}else{previewURL='';el('preview').removeAttribute('src');el('preview').hidden=true;el('preview-empty').hidden=false;}syncPhotoName();};
el('login').onsubmit=async e=>{e.preventDefault();try{await api('/login','POST',Object.fromEntries(new FormData(e.target)));await ready(await api('/me'));}catch(e){show(e);}};
el('search').onsubmit=async e=>{e.preventDefault();if(pending)return;pending=true;show('');el('photo').disabled=true;el('find').disabled=true;try{const file=el('photo').files[0];if(!file||file.size>20*1024*1024)throw Error('Выберите JPEG или PNG до 20 МБ');const methods=[el('method').value];if(page==='compare'){if(el('compare').value===methods[0])throw Error('Выберите два разных метода');methods.push(el('compare').value);}if(!intent||intent.file!==file||JSON.stringify(intent.methods)!==JSON.stringify(methods))intent={key:crypto.randomUUID(),file,methods,upload:local?await prepareLocal(file):file};const draft=intent;
const record=await api('/checks','POST',{key:draft.key,methods});
remember(record);renderResults();
if(record.state==='UPLOADING'){
 const uploaded=await values.upload(draft.upload,record.id,draft.key,{mode:uploadMode,storageOrigin,api});
 if(selections.get(methods.length===2?'compare':'search')?.id===record.id)remember({...record,...uploaded});
 }intent=null;await refresh();}catch(e){
 if(progressDialog.open)minimizeProgress();
 show(active&&['QUEUED','PROCESSING'].includes(active.state)?disconnected:e);
}finally{pending=false;
 if(active?.state==='UPLOADING'){selections.delete(page);active=null;renderResults();}
 el('photo').disabled=false;el('find').disabled=false;}};
for(const b of document.querySelectorAll('[data-page]'))b.onclick=()=>{const wasOpen=el('sidebar').classList.contains('open');go(b.dataset.page);setMenu(false);if(wasOpen)el('content').focus({preventScroll:true});};
el('logout').onclick=async()=>{await api('/logout','POST');location.reload();};el('close-modal').onclick=()=>el('modal').close();
el('users').onsubmit=async e=>{e.preventDefault();try{await api('/users','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();show('Пользователь создан');}catch(e){show(e);}};
el('block').onsubmit=async e=>{e.preventDefault();try{await api('/users/'+encodeURIComponent(new FormData(e.target).get('login'))+'/block','POST');show('Доступ заблокирован');}catch(e){show(e);}};
api('/me').then(ready).catch(()=>{});
