import { createAPI } from './api.js';

export const COMBINATIONS = {
  openclip: 'OpenCLIP', dinov2: 'DINOv2', siglip2: 'SigLIP2',
  openclip_dinov2: 'OpenCLIP + DINOv2', openclip_siglip2: 'OpenCLIP + SigLIP2',
  dinov2_siglip2: 'DINOv2 + SigLIP2', openclip_dinov2_siglip2: 'OpenCLIP + DINOv2 + SigLIP2',
};
const STAGES = {WAITING:'Подготовка', LOCALIZATION:'Выделение областей', EMBEDDING:'Вычисление векторов', RANKING:'Построение рейтингов', SAVING:'Сохранение', FINISHED:'Завершено'};
const ACTIVE = new Set(['QUEUED','RUNNING']);
const SESSION_KEY = 'stand.search.v1';
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const defaultDigest = async file => [...new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()))].map(b=>b.toString(16).padStart(2,'0')).join('');

export class MaskDraft {
  constructor(selection, candidate=null, body=null) {
    this.available = new Map([['query',selection.query.available_region_ordinals]]);
    this.query = new Set((body || selection).query.enabled_region_ordinals);
    this.overrides = new Map((body || selection).candidate_overrides.map(p=>[p.catalog_photo_id,new Set(p.enabled_region_ordinals)]));
    if (candidate) this.available.set(candidate.catalog_photo_id,candidate.regions.map(r=>r.ordinal));
    this.locked = false;
  }
  enabled(photo, ordinal) { return (photo==='query' ? this.query : this.overrides.get(photo) || new Set(this.available.get(photo))).has(ordinal); }
  toggle(photo, ordinal, enabled) {
    if (this.locked || !this.available.get(photo)?.includes(ordinal)) return;
    const selected = photo==='query' ? this.query : new Set(this.overrides.get(photo) || this.available.get(photo));
    enabled ? selected.add(ordinal) : selected.delete(ordinal);
    if (photo !== 'query') {
      if (selected.size === this.available.get(photo).length) this.overrides.delete(photo);
      else this.overrides.set(photo,selected);
    }
  }
  body() {
    return {query:{enabled_region_ordinals:[...this.query].sort((a,b)=>a-b)},candidate_overrides:[...this.overrides].sort(([a],[b])=>a.localeCompare(b)).map(([catalog_photo_id,values])=>({catalog_photo_id,enabled_region_ordinals:[...values].sort((a,b)=>a-b)}))};
  }
}

const HISTORY_STATES={QUEUED:'Ожидает запуска',RUNNING:'Выполняется',COMPLETED:'Завершена',FAILED:'Ошибка',INTERRUPTED:'Прервана'};
const when = value => {const d=new Date(value);return Number.isNaN(d.valueOf())?'Дата недоступна':d.toLocaleString('ru-RU');};
export function historyMarkup(h) {
  const error=h.error?`<p class="ns-notice" role="alert">${esc(h.error)}</p>`:'';
  const loading=h.loading?'<p role="status">Загружаем историю…</p>':'';
  if(h.rootId===null || h.rootId===undefined) {
    return `${error}${loading}${h.groups?.length?`<div class="ns-history-list">${h.groups.map(g=>`<button type="button" class="ns-history-card" data-history-group="${esc(g.root_photo_check_id)}" ${h.loading?'disabled':''}><strong>Группа · ${esc(when(g.latest_created_at))}</strong><span>Проверок: ${g.check_count}${g.root_deleted?' · Исходная проверка удалена':''}</span><span class="ns-hint">${esc(g.root_photo_check_id)}</span><span>Открыть записи →</span></button>`).join('')}</div>`:h.loaded&&!h.error?message('История пока пуста','Проверки появятся здесь после первого запуска.'):''}${h.nextGroups?`<button type="button" data-history-more ${h.loading?'disabled':''}>Ещё группы</button>`:''}`;
  }
  return `<button type="button" data-history-back ${h.loading?'disabled':''}>← Все группы</button>${error}${loading}${h.group?`<p class="ns-hint">Проверок в группе: ${h.group.check_count}. ${h.group.root_deleted?'Исходная проверка удалена; варианты сохранены.':''}</p>`:''}<div class="ns-history-list">${h.items.map(item=>`<div class="ns-history-actions"><button type="button" class="ns-history-card ns-history-entry" data-history-check="${esc(item.id)}" ${h.loading?'disabled':''}>${imageMarkup(item.thumbnail_url,'Фото сохранённой проверки')}<span><strong>${item.kind==='INITIAL'?'Исходная проверка':'Вариант'} · ${esc(when(item.created_at))}</strong><span>${esc(HISTORY_STATES[item.state] || item.state)}${item.outcome?' · '+esc(item.outcome):''}</span><span>Строка Excel: ${esc(item.expected_source_row_input ?? 'не задана')} · ${item.duration_ms===null?'Длительность неизвестна':Number(item.duration_ms)/1000+' с'}</span><span class="ns-hint">${esc(item.id)}</span></span><span>Открыть →</span></button><button type="button" class="ns-delete-action" data-history-delete="${esc(item.id)}" aria-label="Удалить проверку ${esc(item.id)}" ${h.loading?'disabled':''}>Удалить</button></div>`).join('')}</div>${h.nextItems?`<button type="button" data-history-more ${h.loading?'disabled':''}>Ещё записи</button>`:''}`;
}

export class SearchController {
  askDelete(id) {
    if(this.locked)return;
    if(this.state.pendingDelete && this.state.pendingDelete!==id){this.state.message='Сначала завершите предыдущее удаление.';this.changed();return;}
    this.state.deletion={id,error:this.state.pendingDelete?'Удаление не подтверждено. Повтор безопасно продолжит очистку.':''};this.changed();
  }
  cancelDelete() {if(!this.state.deleteSubmitting){this.state.deletion=null;this.changed();}}
  async confirmDelete() {
    const s=this.state;
    if(this.locked || !s.deletion)return;
    const id=s.deletion.id,previous=s.pendingDelete;let confirmed=false;
    s.deleteSubmitting=true;s.pendingDelete=id;s.deletion.error='';this.persist();this.changed();
    try {
      const result=await this.api.remove(id);
      if(result!==null)throw Error('No204');
      confirmed=true;s.pendingDelete=null;s.deletion=null;s.message='Проверка удалена.';
      if(s.check?.id===id){++this.viewEpoch;s.check=null;s.savedId=null;s.results={};s.fromHistory=false;}
      if(s.fileCheckId===id){s.file=null;s.fileSha=null;s.fileCheckId=null;s.control='';}
      s.page='history';
    } catch(error) {
      if(error.definite && !previous)s.pendingDelete=null;
      s.deletion.error=error.code==='BUSY'?'Сейчас выполняется проверка. Повторите удаление после её завершения.':'Удаление ещё не подтверждено. Повторите попытку, даже если запись уже исчезла из истории.';
    } finally {s.deleteSubmitting=false;this.persist();this.changed();}
    if(confirmed){await this.loadHistory(s.history.rootId);if(s.history.notFound)await this.loadHistory();}
    else if(this.api.status && s.deletion?.error.startsWith('Сейчас'))await this.refresh();
  }
  async showHistory() {
    if(this.locked)return;
    ++this.viewEpoch;this.historyOpening=null;this.state.page='history';this.changed();
    if(!this.state.history.loaded)await this.loadHistory();
  }
  showSearch() {if(!this.locked){++this.viewEpoch;this.historyOpening=null;this.state.page='search';this.changed();}}
  async loadHistory(rootId=null, more=false) {
    const h=this.state.history;
    if(this.locked || h.loading)return;
    const cursor=more?(rootId===null?h.nextGroups:h.nextItems):null;
    if(more&&!cursor)return;
    if(h.rootId!==rootId){h.items=[];h.group=null;h.nextItems=null;h.groupLoaded=false;}
    h.rootId=rootId;h.loading=true;h.error='';h.notFound=false;this.changed();
    try {
      const data=await this.api.history(rootId,cursor,20);
      if(rootId===null){h.groups=more?h.groups.concat(data.groups):data.groups;h.nextGroups=data.next_cursor;h.loaded=true;}
      else {h.group=data.group;h.items=more?h.items.concat(data.items):data.items;h.nextItems=data.next_cursor;h.groupLoaded=true;}
    } catch(error) {h.notFound=error.code==='NOT_FOUND';h.error=error.code==='NOT_FOUND'?'Эта группа уже недоступна. Обновите список групп.':'Не удалось загрузить историю. Повторите попытку.';}
    finally {h.loading=false;this.changed();}
  }
  async openHistory(id) {
    if(this.locked)return;
    const h=this.state.history;
    const epoch=++this.viewEpoch;this.historyOpening=epoch;h.error='';this.changed();
    try {
      await this.openCheck(id);
      if(epoch===this.viewEpoch && !this.locked && this.state.check?.id===id){this.state.fromHistory=true;this.state.page='search';this.persist();this.changed();}
    } catch(error) {if(epoch===this.viewEpoch){h.error=error.code==='NOT_FOUND'?'Эта проверка удалена или недоступна. Обновите историю.':'Не удалось открыть проверку. Повторите попытку.';this.changed();}}
    finally {if(this.historyOpening===epoch)this.historyOpening=null;}
  }
  async beginMasks(candidate=null) {
    if (this.locked) return false;
    const pending = this.state.pendingRecalculation;
    const check = pending ? await this.api.check(pending.baseId) : this.state.check;
    if (!check || check.state !== 'COMPLETED' || check.outcome !== 'OK') return false;
    const epoch = this.viewEpoch;
    const selection = await this.api.maskSelection(check.id);
    if (this.locked || epoch !== this.viewEpoch) return false;
    this.state.maskBase = check; this.state.maskCandidate = candidate;
    this.state.maskDraft = new MaskDraft(selection,candidate,pending?.body);
    this.state.maskDraft.locked = Boolean(pending);
    this.state.maskMessage = pending ? 'Ответ не подтверждён. Повтор использует прежний выбор и ключ.' : '';
    this.changed(); return true;
  }
  cancelMasks() {
    if (this.state.pendingRecalculation || this.state.submitting) return;
    this.state.maskDraft = null; this.state.maskBase = null; this.state.maskCandidate = null; this.changed();
  }
  async submitMasks() {
    const s = this.state;
    if (this.locked || !s.maskDraft || !s.status?.can_start) return;
    const body = s.maskDraft.body();
    if (!body.query.enabled_region_ordinals.length) { s.maskMessage='Оставьте хотя бы одну область запроса.'; this.changed(); return; }
    if (!s.pendingRecalculation) s.pendingRecalculation={key:this.uuid(),baseId:s.maskBase.id,body};
    const pending=s.pendingRecalculation;
    ++this.viewEpoch; s.submitting=true; s.maskDraft.locked=true; s.maskMessage=''; this.persist(); this.changed();
    try {
      const receipt=await this.api.recalculate(pending.baseId,pending.body,pending.key);
      if (typeof receipt.id !== 'string' || !receipt.id) throw Error('Invalid receipt');
      s.savedId=receipt.id; s.results={}; s.maskSelection=null; s.maskSelectionId=null;
      s.pendingRecalculation=null; s.maskDraft=null; s.maskBase=null; s.maskCandidate=null;
      s.check={id:receipt.id,kind:'MASK_RECALCULATION',state:'QUEUED',stage:'WAITING',query:{regions:[]}};
      s.message='';
    } catch(error) {
      if (error.definite) { s.pendingRecalculation=null; s.maskDraft.locked=false; s.maskMessage=error.message; }
      else s.maskMessage='Ответ не подтверждён. Повтор использует прежний выбор и ключ.';
    } finally { s.submitting=false; this.persist(); this.changed(); }
    if (!s.maskDraft) await this.refresh();
  }
  constructor(api, {storage = globalThis.sessionStorage, uuid = () => crypto.randomUUID(), digest = defaultDigest, onChange = () => {}} = {}) {
    this.viewEpoch = 0; this.fileEpoch = 0; this.pollError = false;
    this.api = api; this.storage = storage; this.uuid = uuid; this.digest = digest; this.onChange = onChange;
    this.state = {pendingDelete:null,deletion:null,deleteSubmitting:false,page:'search',fromHistory:false,history:{groups:[],items:[],group:null,rootId:null,nextGroups:null,nextItems:null,loaded:false,groupLoaded:false,loading:false,error:''},file:null, control:'', status:null, check:null, results:{}, comboA:'openclip_dinov2_siglip2', comboB:'dinov2', compare:false, submitting:false, uncertain:false, message:'', pending:null, savedId:null, maskDraft:null, maskBase:null, maskCandidate:null, maskMessage:'', pendingRecalculation:null, maskSelection:null, maskSelectionId:null};
    try {
      const saved = JSON.parse(storage?.getItem(SESSION_KEY) || 'null');
      if (saved && typeof saved.id === 'string') {this.state.savedId = saved.id;this.state.fromHistory=saved.fromHistory===true;}
      if(typeof saved?.pendingDelete==='string' && saved.pendingDelete){
        this.state.pendingDelete=saved.pendingDelete;this.state.page='history';
        this.state.history.error='Удаление не подтверждено. Нажмите «Повторить удаление».';
      }
      const recalculation = saved?.pendingRecalculation;
      if (recalculation && typeof recalculation.key === 'string' && typeof recalculation.baseId === 'string' && Array.isArray(recalculation.body?.query?.enabled_region_ordinals) && Array.isArray(recalculation.body?.candidate_overrides)) {
        this.state.pendingRecalculation = recalculation;
        this.state.message = 'Ответ на пересчёт не подтверждён. Откройте выбор областей для повтора.';
      }
      if (saved?.pending && typeof saved.pending.key === 'string' && typeof saved.pending.sha === 'string' && typeof saved.pending.control === 'string') {
        this.state.pending = saved.pending; this.state.control = saved.pending.control; this.state.uncertain = true;
        this.state.message = 'Ответ на отправку не подтверждён. Выберите ту же фотографию для повтора с прежним ключом.';
      }
    } catch { /* Browser storage is optional; the server remains the authority. */ }
  }
  changed() { this.onChange(this.state); }
  persist() {
    try { this.storage?.setItem(SESSION_KEY, JSON.stringify({id:this.state.savedId, fromHistory:this.state.fromHistory, pendingDelete:this.state.pendingDelete, pending:this.state.pending, pendingRecalculation:this.state.pendingRecalculation})); } catch { /* No photo bytes or paths are stored in browser storage. */ }
  }
  get locked() { return Boolean(this.state.deleteSubmitting || this.state.submitting || this.state.status?.ui_locked || ACTIVE.has(this.state.check?.state)); }
  get canSubmit() { return Boolean(this.state.file && !this.state.fromHistory && !this.state.pendingRecalculation && !this.locked && this.state.status?.can_start && (!this.state.check || this.state.fileCheckId === this.state.check.id)); }
  async chooseFile(file) {
    if (this.state.pendingRecalculation) throw Error('Сначала подтвердите результат отправки пересчёта.');
    if (this.locked) throw Error('Дождитесь завершения проверки.');
    if (!file || !['image/png','image/jpeg'].includes(file.type)) throw Error('Выберите фотографию JPEG или PNG.');
    if (!file.size || file.size > 20971520) throw Error('Фотография должна быть не больше 20 МБ.');
    const fileEpoch = ++this.fileEpoch;
    const sha = await this.digest(file);
    if (fileEpoch !== this.fileEpoch) return;
    if (this.locked) throw Error('Дождитесь завершения проверки.');
    if (this.state.pending && sha !== this.state.pending.sha) throw Error('Нужна та же фотография: результат предыдущей отправки ещё не подтверждён.');
    this.state.file = file; this.state.fileSha = sha; this.state.fromHistory=false;
    if (!this.state.pending) { ++this.viewEpoch; this.state.check = null; this.state.savedId = null; this.state.results = {}; this.state.message = ''; this.persist(); }
    this.changed();
  }
  setControl(value) { if (!this.locked && !this.state.pending && !this.state.pendingRecalculation) { this.state.control = value; this.changed(); } }
  async setDisplay(a, b, compare) {
    if (this.locked || !COMBINATIONS[a] || !COMBINATIONS[b]) return;
    Object.assign(this.state, {comboA:a, comboB:b, compare}); this.changed();
    await this.loadResults();
  }
  async loadResults() {
    const check = this.state.check;
    if (!check || ACTIVE.has(check.state)) return;
    const combos = [...new Set(this.state.compare ? [this.state.comboA,this.state.comboB] : [this.state.comboA])];
    await Promise.all(combos.map(async combo => {
      if ((this.state.results[combo] && !this.state.results[combo].unavailable) || !check.available_combinations.includes(combo)) return;
      try {
        const data = await this.api.results(check.id,combo);
        if (this.state.check === check) this.state.results[combo] = data;
      } catch {
        if (this.state.check === check) this.state.results[combo] = {unavailable:true};
      }
    }));
    this.changed();
  }
  async openCheck(id) {
    const epoch = this.viewEpoch;
    const data = await this.api.check(id);
    if (epoch !== this.viewEpoch) return;
    if (data.available_combinations?.length && !data.available_combinations.includes(this.state.comboA)) this.state.comboA = data.available_combinations[0];
    if (this.state.check?.id !== id) { this.state.results = {}; this.state.maskSelection=null; this.state.maskSelectionId=null; }
    if (!this.state.file && !this.state.pending) this.state.control = data.expected_source_row_input || '';
    this.state.check = data; this.state.savedId = id; this.persist(); this.changed();
    await this.loadResults();
    if (data.kind === 'MASK_RECALCULATION' && !ACTIVE.has(data.state) && this.state.maskSelectionId !== id && this.api.maskSelection) {
      try {
        const selection=await this.api.maskSelection(id);
        if (this.state.check?.id === id) { this.state.maskSelection=selection; this.state.maskSelectionId=id; this.changed(); }
      } catch { /* A later poll retries; no recalculation is inferred from a GET failure. */ }
    }
  }
  showDraft() {
    if (this.locked || !this.state.file) return;
    ++this.viewEpoch; this.state.fromHistory=false; this.state.check = null; this.state.savedId = null; this.state.results = {};
    this.persist(); this.changed();
  }
  async loadCandidate(candidate, combo) {
    const check = this.state.check;
    if (!check || this.locked) return undefined;
    const request = this.detailRequest = (this.detailRequest || 0) + 1;
    const epoch = this.viewEpoch;
    const data = candidate ? await this.api.candidate(check.id, candidate, combo) : null;
    if (request !== this.detailRequest || epoch !== this.viewEpoch || this.locked || this.state.check?.id !== check.id) return undefined;
    return data;
  }
  async refresh() {
    if (this.refreshing) return;
    this.refreshing = true;
    try {
      const epoch = this.viewEpoch;
      const status = await this.api.status();
      if (epoch !== this.viewEpoch) return;
      this.state.status = status;
      const id = status.active_photo_check_id || (this.historyOpening==null && this.state.savedId!==this.state.pendingDelete ? this.state.savedId : null);
      if (id) await this.openCheck(id);
      if (this.pollError && !this.state.uncertain) this.state.message = '';
      this.pollError = false;
    } catch {
      this.pollError = true;
      // Preserve a known busy lock; a failed observation is never proof of completion.
      if (this.state.status) this.state.status = {...this.state.status, can_start:false};
      this.state.message = 'Связь со стендом потеряна. Обновите статус; проверка могла продолжиться.';
    } finally { this.refreshing = false; this.changed(); }
  }
  async submit() {
    if (!this.canSubmit) return;
    const s = this.state;
    if (!s.pending) s.pending = {key:this.uuid(), sha:s.fileSha, control:s.control};
    ++this.viewEpoch; s.submitting = true; s.message = ''; this.persist(); this.changed();
    try {
      const receipt = await this.api.post(s.file,s.pending.control,s.pending.key);
      if (typeof receipt.id !== 'string' || !receipt.id) throw Error('Invalid receipt');
      s.savedId = receipt.id; s.fileCheckId = receipt.id; s.pending = null; s.uncertain = false; s.results = {};
      this.persist();
      // Remain locked until a status/check observation confirms the terminal state.
      s.check = {id:receipt.id,state:'QUEUED',stage:'WAITING',query:{regions:[]}};
    } catch (error) {
      if (error.definite) { s.pending = null; s.uncertain = false; s.message = error.message; }
      else { s.uncertain = true; s.message = 'Ответ на отправку потерян. Повтор использует ту же фотографию и прежний ключ.'; }
      this.persist();
    } finally { s.submitting = false; this.changed(); }
    await this.refresh();
  }
}

const message = (heading, text='') => `<section class="ns-message"><h2>${esc(heading)}</h2><p>${esc(text)}</p></section>`;
function resultBlock(state, combo) {
  const data = state.results[combo];
  if (!data) return message('Получаем результат', COMBINATIONS[combo]);
  if (data.unavailable) return message('Результат комбинации недоступен',COMBINATIONS[combo]);
  const warning = (data.history_status === 'FAILED' ? '<p class="ns-notice">Не сохранён в историю. После перезапуска результат может быть недоступен.</p>' : '') + (data.completeness === 'PARTIAL' ? '<p class="ns-notice">Часть результата недоступна.</p>' : '');
  const overrides = new Set((state.maskSelection?.candidate_overrides || []).map(p=>p.catalog_photo_id));
  const links = (data.available_matches || []).filter(m=>data.completeness==='PARTIAL' || overrides.has(m.catalog_photo_id));
  const matches = links.length ? `<section class="ns-message"><h3>${data.completeness==='PARTIAL'?'Доступные сопоставления':'Кандидаты с изменённым выбором'}</h3><p>Откройте фото, чтобы посмотреть пары или вернуть области в поиск.</p><div class="ns-pairs">${links.map((match,i)=>`<button type="button" data-candidate="${esc(match.candidate_id)}" data-combo="${combo}" aria-label="Сохранённое сопоставление ${i+1}">Посмотреть пары · ${i+1}</button>`).join('')}</div></section>` : '';
  return `<section class="ns-combination"><h2 class="ns-combination-name">${esc(COMBINATIONS[combo])}</h2>${warning}<div class="ns-columns">${['all_query_regions','assigned_pairs'].map((formula,index)=>{
    const ranking = data.rankings.find(r=>r.formula === formula);
    const position = data.expected.status === 'NOT_PROVIDED' ? '' : `<div class="ns-position"><span>Строка ${esc(data.expected.input)}<small>${esc(data.expected.message || (ranking?.expected_rank ? 'Место в полном рейтинге' : 'Позиция недоступна'))}</small></span>${ranking?.expected_rank ? `<strong>${ranking.expected_rank}</strong>` : ''}</div>`;
    return `<section class="ns-ranking" aria-label="${index?'Вторая':'Первая'} формула, ${esc(COMBINATIONS[combo])}"><div class="ns-ranking-head"><h3>${index?'Вторая':'Первая'} формула</h3><p class="ns-formula">Сумма сходств / ${index?'назначенные пары':'все области запроса'}</p>${position}</div>${!ranking?'<p class="ns-panel-note">Рейтинг недоступен</p>':`<div class="ns-rank-list">${ranking.items.map(item=>`<button type="button" class="ns-result-card" data-candidate="${esc(item.candidate_id)}" data-combo="${combo}" aria-label="Место ${item.rank}, строка Excel ${item.source_row}, открыть детали"><span class="ns-rank-no">${item.rank}</span>${imageMarkup(item.photo_url,`Фото товара из строки ${item.source_row}`)}<span class="ns-result-text"><span class="ns-result-row">Строка ${item.source_row}</span><span class="ns-score">Сходство ${Number(item.score).toFixed(4)}</span></span><span class="ns-result-arrow" aria-hidden="true">›</span></button>`).join('') || '<p class="ns-panel-note">Нет доступных кандидатов</p>'}</div><div class="ns-panel-note">Показано ${ranking.items.length} из ${data.candidate_count}</div>`}</section>`;
  }).join('')}</div>${matches}</section>`;
}
export function resultsMarkup(state) {
  const check = state.check;
  if (!check) return '<div class="ns-ready-placeholder"><div><h2>Выберите фото для поиска</h2><p>Результаты появятся здесь после проверки.</p></div></div>';
  if (ACTIVE.has(check.state)) return message('Проверка выполняется',STAGES[check.stage]);
  if (check.outcome === 'NO_NAILS') return message('Области не найдены','На фотографии не удалось выделить области для сравнения. Выберите другое фото.');
  const failed = ['FAILED','INTERRUPTED'].includes(check.state) ? message('Проверка прервана',check.error?.message || check.outcome || 'Результат не получен.') : '';
  if (!check.available_combinations?.length) return failed || message('Результат недоступен');
  const combos = state.compare ? [state.comboA,state.comboB] : [state.comboA];
  return failed + [...new Set(combos)].map(c=>resultBlock(state,c)).join('');
}
function safeImage(url) { return typeof url === 'string' && /^\/api\/photo_check\/[A-Za-z0-9_/?&=.%+-]+$/.test(url) ? esc(url) : ''; }
function imageMarkup(url,alt) { const safe = safeImage(url); return safe ? `<img src="${safe}" alt="${esc(alt)}" loading="lazy">` : '<span class="ns-missing-image">Изображение недоступно</span>'; }
function regionsMarkup(photo, prefix, show, draft=null, photoId="query") {
  const original = safeImage(photo.original_url);
  // The SVG mask uses the original mask pixels, not an invented bounding box.
  return `<div class="ns-image-stage">${original ? `<svg viewBox="0 0 300 260" role="img" aria-label="Фото ${prefix}"><image href="${original}" width="300" height="260" preserveAspectRatio="xMidYMid meet"/>${show ? photo.regions.map((r,i)=>{
    const mask = safeImage(r.mask_url); if (!mask) return '';
    const id = `mask-${prefix}-${i}`;
    return `<defs><mask id="${id}"><image href="${mask}" width="300" height="260" preserveAspectRatio="xMidYMid meet"/></mask></defs><rect width="300" height="260" fill="var(--ns-blue)" opacity="0.35" mask="url(#${id})"/>`;
  }).join('') : ''}</svg>` : '<p class="ns-hint">Оригинал недоступен</p>'}</div><div class="ns-crops">${photo.regions.map(r=>`<div class="ns-crop-item">${show ? imageMarkup(r.mask_url,`Маска области ${r.ordinal}`) : ''}${imageMarkup(r.crop_url,`Кроп области ${r.ordinal}`)}${draft?`<label class="ns-check"><input type="checkbox" data-mask-photo="${esc(photoId)}" data-mask-ordinal="${r.ordinal}" ${draft.enabled(photoId,r.ordinal)?'checked':''} ${draft.locked?'disabled':''}>Область №${r.ordinal}</label>`:`<span>№${r.ordinal}${r.enabled?'':' · исключена'}</span>`}</div>`).join('')}</div>`;
}

export function displayPhoto(state, blobURL) {
  const belongs = !state.fromHistory && (!state.check || state.fileCheckId === state.check.id);
  return {url:(belongs ? blobURL : null) || safeImage(state.check?.query?.original_url), name:belongs && state.file ? state.file.name : 'Сохранённая фотография', control:belongs ? state.control : (state.check?.expected_source_row_input || ''), readOnly:Boolean(state.check && !belongs)};
}

export function dialogFocusTarget(nodes, current, reverse) {
  if (!nodes.length) return null;
  if (!nodes.includes(current)) return reverse ? nodes.at(-1) : nodes[0];
  if (reverse && current === nodes[0]) return nodes.at(-1);
  if (!reverse && current === nodes.at(-1)) return nodes[0];
  return null;
}

function boot() {
  const $ = id => document.getElementById(id);
  const api = createAPI(); let preview = null, lastFile = null, detail = null, detailInitiator = null;
  const c = new SearchController(api,{onChange:render});
  const busy = $('ns-process-dialog'), modal = $('ns-detail-dialog'), deleteDialog=$('ns-delete-dialog');
  let deleteInitiator=null;
  for (const id of ['ns-combo-a','ns-combo-b']) $(id).innerHTML = Object.entries(COMBINATIONS).map(([k,v])=>`<option value="${k}">${k==='openclip_dinov2_siglip2'?'Все три модели':v}</option>`).join('');
  function render() {
    const s = c.state;
    $('ns-resume-delete').hidden=!s.pendingDelete;
    $('ns-resume-delete').disabled=c.locked;
    $('ns-delete-confirm').disabled=Boolean(s.deleteSubmitting);
    $('ns-delete-cancel').disabled=Boolean(s.deleteSubmitting);
    $('ns-delete-confirm').textContent=s.deleteSubmitting?'Удаляем…':s.pendingDelete?'Повторить удаление':'Удалить';
    $('ns-delete-error').textContent=s.deletion?.error || '';
    $('ns-delete-record').textContent=s.deletion?.id || '';
    if(s.deletion && !deleteDialog.open && !c.locked)deleteDialog.showModal();
    if(!s.deletion && deleteDialog.open)deleteDialog.close();
    const historyPage=s.page==='history';
    $('ns-search-page').hidden=historyPage; $('ns-history-page').hidden=!historyPage;
    $('ns-nav-search').setAttribute('aria-pressed',String(!historyPage));
    $('ns-nav-history').setAttribute('aria-pressed',String(historyPage));
    $('ns-nav-search').disabled=c.locked; $('ns-nav-history').disabled=c.locked;
    $('ns-history-refresh').disabled=c.locked || s.history.loading;
    const historyHTML=historyMarkup(s.history);
    if($('ns-history-content').innerHTML!==historyHTML)$('ns-history-content').innerHTML=historyHTML;
    if (s.file !== lastFile) { if (preview) URL.revokeObjectURL(preview); preview = s.file ? URL.createObjectURL(s.file) : null; lastFile = s.file; }
    const displayed = displayPhoto(s, preview);
    const source = displayed.url;
    $('ns-query-preview').dataset.empty = String(!source);
    $('ns-fileline').hidden = !source;
    const previewMarkup = source ? `<img src="${source}" alt="Фото для поиска">` : '<button type="button" class="ns-upload-area" id="ns-pick-photo"><span class="ns-upload-arrow" aria-hidden="true">↑</span><span class="ns-upload-label">Выбрать фото</span><span class="ns-upload-types">JPEG или PNG · до 20 МБ</span></button>';
    if ($('ns-query-preview').innerHTML !== previewMarkup) $('ns-query-preview').innerHTML = previewMarkup;
    $('ns-filename').textContent = source ? displayed.name : 'Фотография не выбрана';
    if ($('ns-row').value !== displayed.control) $('ns-row').value = displayed.control;
    const otherCheck = Boolean(s.check && s.file && (s.fromHistory || s.fileCheckId !== s.check.id));
    $('ns-row').disabled = c.locked || Boolean(s.pending) || displayed.readOnly;
    $('ns-return-draft').hidden = !otherCheck;
    $('ns-return-draft').textContent = `Вернуться к фото «${s.file?.name || ''}»`;
    $('ns-change-photo').disabled = c.locked;
    $('ns-resume-masks').hidden = !(s.maskDraft || s.pendingRecalculation);
    $('ns-resume-masks').disabled = c.locked;
    $('ns-search').disabled = !c.canSubmit;
    $('ns-search').textContent = s.uncertain ? 'Повторить отправку' : 'Найти';
    $('ns-combo-a').value = s.comboA; $('ns-combo-b').value = s.comboB;
    $('ns-compare').checked = s.compare; $('ns-second-combo').hidden = !s.compare;
    $('ns-notice').textContent = s.message || (s.status?.cleanup_status === 'UNCONFIRMED' ? 'Освобождение ресурсов не подтверждено. Просмотр доступен, новая проверка пока невозможна.' : s.status && !s.status.ready ? 'Стенд ещё не готов к проверке.' : '');
    $('ns-result-status').textContent = c.locked ? 'Идёт проверка' : s.check?.state === 'COMPLETED' ? 'Проверка завершена' : s.status?.ready ? 'Готов к проверке' : 'Стенд недоступен';
    const markup = resultsMarkup(s);
    if ($('ns-results').innerHTML !== markup) $('ns-results').innerHTML = markup;
    $('ns-query-detail').hidden = !s.check?.query?.regions?.length;
    const record=s.check;
    $('ns-check-info').hidden=!s.fromHistory || !record;
    if(s.fromHistory && record){
      $('ns-check-info').innerHTML=`<h3>Условия сохранённой проверки</h3><dl><dt>Результат</dt><dd>${esc(HISTORY_STATES[record.state] || record.state)} · ${esc(record.outcome || 'Ещё не получен')}</dd><dt>Длительность</dt><dd>${record.duration_ms===null?'Неизвестна':Number(record.duration_ms)/1000+' с'}</dd><dt>Данные</dt><dd>${record.query?.completeness==='PARTIAL'?'Часть исходных данных недоступна':'Исходные данные доступны'}</dd><dt>История</dt><dd>${record.history_status==='FAILED'?'Не сохранена; доступна только в текущем сеансе':record.history_status==='PARTIAL'?'Сохранена частично':'Сохранена'}</dd><dt>Снимок корпуса</dt><dd>${esc(record.corpus_version)}</dd><dt>Условия обработки</dt><dd>${esc(record.processing?.id)}${(record.processing?.models || []).map(m=>`<br>${esc(m.model_key)} · ${esc(m.revision)}`).join('')}</dd></dl>`;
    }
    $('ns-region-count').textContent = `Автоматически выделено областей: ${s.check?.query?.regions?.length || 0}`;
    updateMaskActions();
    if (c.locked && !s.deleteSubmitting && !(s.submitting && s.maskDraft)) {
      if(deleteDialog.open)deleteDialog.close();
      if (modal.open) modal.close();
      if (!busy.open) busy.showModal();
      $('ns-app-content').inert = true;
      $('ns-processing-stage').textContent = STAGES[s.check?.stage] || 'Отправка фотографии';
      $('ns-processing-note').textContent = s.message;
      $('ns-stage-list').innerHTML = Object.entries(STAGES).filter(([k])=>k!=='FINISHED' && (s.check?.kind !== 'MASK_RECALCULATION' || !['LOCALIZATION','EMBEDDING'].includes(k))).map(([k,v])=>`<div class="${k===s.check?.stage?'ns-current':''}"><span class="ns-stage-dot"></span>${v}${k==='EMBEDDING'&&s.check?.current_model?' · '+esc(s.check.current_model):''}</div>`).join('');
    } else { if (busy.open) busy.close(); $('ns-app-content').inert = false; }
  }
  function showError(error) { c.state.message = error.message || 'Действие не выполнено.'; render(); }
  function drawDetail() {
    const s = c.state, check = s.maskDraft ? s.maskBase : s.check;
    if (s.maskDraft) detail = s.maskCandidate;
    $('ns-detail-title').textContent = s.maskDraft ? 'Изменить маски' : detail ? `Кандидат · строка Excel ${detail.source_row}` : 'Области запроса';
    const query = check.query;
    updateMaskActions();
    $('ns-detail-content').innerHTML = `<div class="ns-detail-images"><div><p class="ns-image-label">Фото запроса</p>${regionsMarkup(query,'query',$('ns-show-masks').checked,s.maskDraft)}</div>${detail?`<div><p class="ns-image-label">Фото кандидата</p>${regionsMarkup(detail,'candidate',$('ns-show-masks').checked,s.maskDraft,detail.catalog_photo_id)}</div>`:''}</div>${detail?`<h3 class="ns-detail-pairs-title">Назначенные пары: запрос → кандидат</h3><div class="ns-pairs">${detail.pairs.map(p=>`<span class="ns-pair">${p.query_region} → ${p.candidate_region} · ${Number(p.similarity).toFixed(4)}</span>`).join('') || 'Назначенных пар нет'}</div><p class="ns-hint">Без пары в запросе: ${detail.unmatched_query_regions.join(', ') || 'нет'}. Без пары у кандидата: ${detail.unmatched_candidate_regions.join(', ') || 'нет'}.</p>`:''}`;
  }
  async function openDetail(button) {
    if (c.locked || !c.state.check) return;
    detailInitiator = button; const check = c.state.check;
    try {
      const loaded = await c.loadCandidate(button.dataset.candidate,button.dataset.combo);
      if (loaded === undefined || c.locked || c.state.check?.id !== check.id) return;
      if (!c.state.pendingRecalculation) c.cancelMasks();
      detail = loaded;
      $('ns-show-masks').checked = true; drawDetail(); modal.showModal();
    } catch (error) { showError(error); }
  }
  function updateMaskActions() {
    const s=c.state, editing=Boolean(s.maskDraft), pending=Boolean(s.pendingRecalculation);
    $('ns-edit-masks').hidden=editing;
    $('ns-edit-masks').disabled=c.locked || s.check?.state!=='COMPLETED' || s.check?.outcome!=='OK' || Boolean(s.pending);
    $('ns-save-masks').hidden=!editing;
    $('ns-save-masks').disabled=c.locked || !s.status?.can_start;
    $('ns-save-masks').textContent=pending?'Повторить пересчёт':'Сохранить и пересчитать';
    $('ns-cancel-masks').hidden=!editing;
    $('ns-cancel-masks').disabled=s.submitting;
    $('ns-cancel-masks').textContent=pending?'Закрыть':'Отменить изменения';
    $('ns-close-detail').disabled=s.submitting;
    $('ns-mask-message').textContent=s.maskMessage || (editing?'Выберите области, которые участвуют в поиске. Скрытие масок не меняет выбор.':'');
    for (const node of $('ns-detail-content').querySelectorAll('[data-mask-photo]')) node.disabled=Boolean(s.submitting || pending);
  }
  $('ns-edit-masks').addEventListener('click',async()=>{try {if(await c.beginMasks(detail)){drawDetail();$('ns-close-detail').focus();}}catch(error){showError(error);}});
  $('ns-resume-masks').addEventListener('click',async e=>{
    detailInitiator=e.currentTarget;
    try { if (c.state.maskDraft || await c.beginMasks()) {detail=c.state.maskCandidate;drawDetail();modal.showModal();} }catch(error){showError(error);}
  });
  $('ns-detail-content').addEventListener('change',e=>{
    if (!e.target.dataset.maskPhoto || !c.state.maskDraft || c.locked) return;
    c.state.maskDraft.toggle(e.target.dataset.maskPhoto,Number(e.target.dataset.maskOrdinal),e.target.checked);
    c.state.maskMessage=''; updateMaskActions();
  });
  $('ns-save-masks').addEventListener('click',async()=>{await c.submitMasks();if(!c.state.maskDraft&&modal.open)modal.close();updateMaskActions();});
  $('ns-cancel-masks').addEventListener('click',()=>{c.cancelMasks();modal.close();});
  modal.addEventListener('cancel',e=>{if(c.state.submitting)e.preventDefault();});
  $('ns-resume-delete').addEventListener('click',e=>{deleteInitiator=e.currentTarget;c.askDelete(c.state.pendingDelete);});
  $('ns-delete-confirm').addEventListener('click',()=>c.confirmDelete());
  $('ns-delete-cancel').addEventListener('click',()=>c.cancelDelete());
  deleteDialog.addEventListener('cancel',e=>{if(c.state.deleteSubmitting)e.preventDefault();else c.cancelDelete();});
  deleteDialog.addEventListener('close',()=>{
    if(!c.locked){c.cancelDelete();if(deleteInitiator?.isConnected && !deleteInitiator.hidden)deleteInitiator.focus();else $('ns-nav-history').focus();}
  });
  $('ns-nav-history').addEventListener('click',()=>c.showHistory());
  $('ns-nav-search').addEventListener('click',()=>c.showSearch());
  $('ns-history-refresh').addEventListener('click',()=>c.loadHistory(c.state.history.rootId));
  $('ns-history-content').addEventListener('click',async event=>{
    const node=event.target.closest('button');if(!node || c.locked)return;
    if(node.hasAttribute('data-history-delete')){deleteInitiator=node;c.askDelete(node.dataset.historyDelete);}
    else if(node.hasAttribute('data-history-group'))await c.loadHistory(node.dataset.historyGroup);
    else if(node.hasAttribute('data-history-check')){await c.openHistory(node.dataset.historyCheck);if(c.state.page==='search')$('ns-search-title').focus();}
    else if(node.hasAttribute('data-history-back'))await c.loadHistory();
    else if(node.hasAttribute('data-history-more'))await c.loadHistory(c.state.history.rootId,true);
  });
  $('ns-query-preview').addEventListener('click',()=>{if (!c.locked) $('ns-file').click();});
  $('ns-change-photo').addEventListener('click',()=>$('ns-file').click());
  $('ns-file').addEventListener('change',async e=>{try { if (e.target.files[0]) await c.chooseFile(e.target.files[0]); } catch(error) {showError(error);} finally { e.target.value = ''; }});
  $('ns-row').addEventListener('input',e=>c.setControl(e.target.value));
  $('ns-return-draft').addEventListener('click',()=>c.showDraft());
  $('ns-search').addEventListener('click',()=>c.submit());
  $('ns-refresh').addEventListener('click',()=>c.refresh()); $('ns-busy-refresh').addEventListener('click',()=>c.refresh());
  for (const id of ['ns-combo-a','ns-combo-b','ns-compare']) $(id).addEventListener('change',()=>c.setDisplay($('ns-combo-a').value,$('ns-combo-b').value,$('ns-compare').checked));
  $('ns-results').addEventListener('click',e=>{const button=e.target.closest('[data-candidate]');if(button)openDetail(button);});
  $('ns-query-masks').addEventListener('click',e=>openDetail(e.currentTarget));
  $('ns-show-masks').addEventListener('change',drawDetail);
  $('ns-close-detail').addEventListener('click',()=>modal.close());
  modal.addEventListener('close',()=>{ if (!c.locked) {c.cancelMasks();} if (!c.locked) { if (detailInitiator?.isConnected) detailInitiator.focus(); else $('ns-query-masks').focus(); } });
  busy.addEventListener('cancel',e=>e.preventDefault());
  for (const dialog of [busy,modal,deleteDialog]) dialog.addEventListener('keydown',event=>{
    if (event.key !== 'Tab') return;
    const nodes = [...dialog.querySelectorAll('button,input,select,[tabindex="0"]')].filter(node=>!node.disabled && !node.hidden);
    const target = dialogFocusTarget(nodes,document.activeElement,event.shiftKey);
    if (target) { event.preventDefault(); target.focus(); }
  });
  document.addEventListener('error',e=>{if(e.target instanceof HTMLImageElement) {const text=document.createElement('span');text.className='ns-missing-image';text.textContent='Изображение недоступно';e.target.replaceWith(text);}},true);
  // Use the OS theme, as in the approved source. No preferences are changed.
  render();
  if(c.state.page==='history')c.showHistory();
  const poll = async()=>{await c.refresh();setTimeout(poll,1000);};poll();
  window.addEventListener('pagehide',()=>{if(preview)URL.revokeObjectURL(preview);});
}
if (typeof document !== 'undefined') boot();
