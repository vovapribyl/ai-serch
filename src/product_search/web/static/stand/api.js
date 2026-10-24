// Transport only. A failed/late POST never authorizes an automatic second command.
export function createAPI(fetcher = globalThis.fetch, timeoutMs = 15000) {
  async function request(path, options = {}, noContent = false) {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), timeoutMs);
    try {
      const response = await fetcher(path, {...options, signal: abort.signal, cache: 'no-store', credentials: 'same-origin', redirect: 'error'});
      if (response.status === 204) return null;
      if (response.ok && noContent) throw Error("Удаление не подтверждено сервером.");
      const data = await response.json();
      if (!response.ok) {
        const error = new Error(data.error?.message || 'Не удалось получить ответ сервера.');
        error.code = data.error?.code;
        // Only an explicit command rejection proves that no command was accepted.
        error.definite = [400,409,413,415,422,503].includes(response.status) && Boolean(error.code);
        throw error;
      }
      return data;
    } finally { clearTimeout(timer); }
  }
  const checkPath = id => '/api/photo_check/' + encodeURIComponent(id);
  return {
    remove: id => request(checkPath(id),{method:'DELETE'},true),
    history: (root=null, cursor=null, limit=20) => {
      const query=new URLSearchParams({limit:String(limit)});
      if(root!==null)query.set('root_photo_check_id',root);
      if(cursor!==null)query.set('cursor',cursor);
      return request('/api/photo_check?'+query);
    },
    maskSelection: id => request(checkPath(id) + '/mask-selection'),
    recalculate: (id, body, key) => request(checkPath(id) + '/recalculate', {method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)}),
    status: () => request('/api/status'),
    check: id => request(checkPath(id)),
    results: (id, combo) => request(checkPath(id) + '/results?combination=' + encodeURIComponent(combo)),
    candidate: (id, candidate, combo) => request(checkPath(id) + '/candidates/' + encodeURIComponent(candidate) + '?combination=' + encodeURIComponent(combo)),
    post(file, control, key) {
      const body = new FormData(); body.append('photo', file);
      if (control !== '') body.append('expected_source_row', control);
      return request('/api/photo_check', {method: 'POST', headers: {'Idempotency-Key': key}, body});
    },
  };
}
