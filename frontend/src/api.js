export async function api(path, params, opts = {}) {
  const url = new URL(path, window.location.origin);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v);
    }
  }
  const init = { method: opts.method || 'GET' };
  if (opts.body) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(opts.body);
  }
  let r;
  try {
    r = await fetch(url, init);
  } catch (e) {
    throw new Error('Cannot reach the API. Is the FastAPI server running?');
  }
  let data = null;
  if ((r.headers.get('content-type') || '').includes('json')) {
    try { data = await r.json(); } catch (e) { data = null; }
  }
  if (!r.ok) {
    const d = data && (data.detail || data.message);
    const msg = typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => x.msg || JSON.stringify(x)).join('; ') : `Request failed (${r.status})`;
    throw new Error(msg);
  }
  return data;
}

const cache = new Map();

/** Session cache for read-only metadata so tab switches are instant. Failed requests are not cached. */
export function fetchCached(key, fn) {
  if (!cache.has(key)) {
    const p = Promise.resolve().then(fn).catch((e) => {
      cache.delete(key);
      throw e;
    });
    cache.set(key, p);
  }
  return cache.get(key);
}

export const apiPost = (path) => api(path, null, { method: 'POST' });
