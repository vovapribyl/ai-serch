export const values = {
 async upload(file,id,key,{mode,storageOrigin,api,fetcher=fetch}){
  if(mode!=='signed')return api('/checks/'+id+'/photo?key='+key,'PUT',file);
  if(!['image/png','image/jpeg'].includes(file.type))throw Error('Выберите JPEG или PNG');
  const sha=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('');
  const ticket=await api('/checks/'+id+'/upload','POST',{key,size:file.size,mime:file.type,sha});
  if(new URL(ticket.post.url).origin!==storageOrigin)throw Error('Недоверенный адрес хранилища');
  const form=new FormData();for(const [field,value] of Object.entries(ticket.post.fields))form.append(field,value);form.append('file',file);
  const sent=await fetcher(ticket.post.url,{method:'POST',body:form,credentials:'omit',redirect:'error'});
  if(!sent.ok)throw Error('Не удалось загрузить фото. Повторите отправку');
  return api('/checks/'+id+'/confirm-upload','POST',{key,version:sent.headers.get('x-amz-version-id')||null});
 },
 evaluation(target,position,reason){
  if(target===null)return 'Не оценивается: правильный товар не указан';
  if(reason&&reason!=='PHOTO_REFUSED')return 'Исключено: технический отказ';
  return (position===null?'Позиция неизвестна':'Место '+position)+' · '+(position!==null&&position<=10?'попадание':'промах');
 },
 fit(width,height){
  const scale=Math.min(1,Math.sqrt(2359296/(width*height)));
  return [Math.max(1,Math.floor(width*scale)),Math.max(1,Math.floor(height*scale))];
 },
 target(value,cards){
  if(cards[value.trim()]?.sku===null)return Number(value.trim());
  if(value.trim()==='')return null;
  const match=Object.entries(cards).find(([,card])=>card.sku===value.trim());
  if(!match)throw Error('Артикул не найден в версии каталога этой проверки. Отметка сохранена без изменений.');
  return Number(match[0]);
 }
};
