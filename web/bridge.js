// Cầu nối: trang chat (viết cho artifact Claude) gọi máy chủ của công ty thay cho claude.use('db') / claude.use('sample').
// - db: lưu trên máy chủ (SQLite), cập nhật mỗi 3 giây.
// - sample: gọi Claude API bằng khoá của công ty, người dùng không cần tài khoản Claude.
(function () {
  const U = window.__TB_USER || {};
  const POLL = 3000;
  const subs = new Set();

  async function api(method, url, body, signal) {
    const r = await fetch(url, {method, signal, credentials: 'same-origin',
      headers: body ? {'Content-Type': 'application/json'} : {}, body: body ? JSON.stringify(body) : undefined});
    if (r.status === 401) { location.href = '/login'; throw {code: 'not_granted', message: 'Hết phiên đăng nhập'}; }
    let d = null; try { d = await r.json(); } catch (e) {}
    if (!r.ok) { const e = (d && d.error) || {}; throw {code: e.code || ('http_' + r.status), message: e.message || ''}; }
    return d;
  }

  // ---------------- db (giống Firestore ở mức trang cần)
  function snapshot(docs) {
    return {docs: docs.map(d => ({id: d.id, data: () => d.data})), metadata: {fromCache: false}};
  }
  function subscribe(col, q, cb, err) {
    const s = {col, q, cb, err, v: null, timer: null, alive: true};
    const tick = async () => {
      if (!s.alive) return;
      try {
        const p = new URLSearchParams({...q, v: s.v || ''});
        const d = await api('GET', `/api/db/${col}?${p}`);
        if (!d.unchanged) { s.v = d.version; cb(snapshot(d.docs || [])); }
      } catch (e) { if (err) err(e); }
      if (s.alive) s.timer = setTimeout(tick, POLL);
    };
    s.refresh = () => { clearTimeout(s.timer); tick(); };
    subs.add(s); tick();
    return () => { s.alive = false; clearTimeout(s.timer); subs.delete(s); };
  }
  const refreshAll = col => { for (const s of subs) if (s.col === col) { s.v = null; s.refresh(); } };
  function collection(col) {
    const query = (q) => ({
      orderBy: (f, dir) => query({...q, order: f, dir: dir || 'asc'}),
      limit: (n) => query({...q, limit: n}),
      onSnapshot: (cb, err) => subscribe(col, q, cb, err),
    });
    return Object.assign(query({}), {
      doc: (id) => ({
        set: async (data) => { await api('PUT', `/api/db/${col}/${encodeURIComponent(id)}`, data); refreshAll(col); },
        update: async (data) => { await api('PATCH', `/api/db/${col}/${encodeURIComponent(id)}`, data); refreshAll(col); },
        delete: async () => { await api('DELETE', `/api/db/${col}/${encodeURIComponent(id)}`); refreshAll(col); },
      }),
    });
  }
  const db = Object.freeze({collection});

  // ---------------- sample (Claude)
  async function blobToPart(b) {
    // thu ảnh về tối đa 2000px, JPEG, để dưới giới hạn 5MB của Claude API
    try {
      const bm = await createImageBitmap(b), sc = Math.min(1, 2000 / Math.max(bm.width, bm.height));
      const c = document.createElement('canvas'); c.width = Math.round(bm.width * sc); c.height = Math.round(bm.height * sc);
      const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bm, 0, 0, c.width, c.height);
      b = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.88));
    } catch (e) {}
    const buf = new Uint8Array(await b.arrayBuffer()); let s = '';
    for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    return {data: btoa(s), type: b.type || 'image/jpeg'};
  }
  async function call(input, opts, json) {
    opts = opts || {};
    const body = {json};
    if (typeof input === 'string') body.prompt = input; else body.messages = input;
    if (opts.images && opts.images.length) body.images = await Promise.all(opts.images.map(blobToPart));
    return api('POST', '/api/claude', body, opts.signal);
  }
  const sample = async (input, opts) => { const d = await call(input, opts, false); if (opts && opts.onText) opts.onText({text: d.text, delta: d.text}); return {text: d.text, truncated: false}; };
  sample.json = async (input, opts) => (await call(input, opts, true)).value;
  sample.limits = async () => ({images: true, webSearch: false});

  window.claude = Object.freeze({use: async (name) => name === 'db' ? db : (name === 'sample' && U.claude ? sample : null)});

  // ---------------- giao diện theo vai trò
  document.addEventListener('DOMContentLoaded', () => {
    const r = document.querySelector('.top .r') || document.querySelector('header');
    if (r) {
      const p = document.createElement('p');
      p.innerHTML = `<b></b> · ${U.role === 'pcv' ? 'Nhân viên PCV' : 'Đại lý'} · <a href="/logout">Đăng xuất</a>`;
      p.querySelector('b').textContent = U.name || '';
      r.appendChild(p);
    }
    if (U.role !== 'pcv') {
      const t = document.querySelector('.tabs button[data-view=admin]'); if (t) t.hidden = true;
      const st = document.createElement('style'); st.textContent = '#vadmin{display:none!important}'; document.head.appendChild(st);
    }
  });
})();
