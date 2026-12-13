// Memories: people pin a memory of a place to a spot on the map, and everyone reads the ones that are shown. viewer.js
// loads this file only once the Memories tool is turned on, and calls window.icMemories(on) to show or hide the layer.
// A memory is shown only once the server has checked it (GET /api/memories serves nothing else); this browser keeps the
// ones it pinned itself (localStorage ic-mems), so it sees them waiting and can take them back.
(() => {
  const ta = document.documentElement.lang === 'ta';
  const EN = {
    hint: 'Click a spot to pin a memory of it · Esc closes', ask: 'Your memory of this spot', text: 'What do you remember here?',
    name: 'Name to show (optional)', year: 'Year (optional)', cancel: 'Cancel', save: 'Save', close: 'Close',
    saved: 'Thanks. It shows on the map once it has been checked, usually within a minute or two.', fail: 'Could not save that memory.',
    waiting: 'Only you see this until it has been checked.', back: 'Take it back', taken: 'Taken back.', flag: 'Flag', flagged: 'Thanks, flagged.',
    many: 'memories here',
  };
  const TA = {
    hint: 'ஓர் இடத்தைத் தொட்டு அதைப் பற்றிய நினைவைப் பதியுங்கள் · Esc மூடும்', ask: 'இந்த இடம் பற்றிய உங்கள் நினைவு', text: 'இங்கே உங்களுக்கு என்ன நினைவிருக்கிறது?',
    name: 'காட்ட வேண்டிய பெயர் (விருப்பம்)', year: 'ஆண்டு (விருப்பம்)', cancel: 'ரத்து', save: 'சேமி', close: 'மூடு',
    saved: 'நன்றி. சரிபார்த்த பின் இது வரைபடத்தில் தெரியும்; பொதுவாக ஓரிரு நிமிடங்களில்.', fail: 'அந்த நினைவைச் சேமிக்க முடியவில்லை.',
    waiting: 'சரிபார்க்கும் வரை இது உங்களுக்கு மட்டுமே தெரியும்.', back: 'திரும்பப் பெறு', taken: 'திரும்பப் பெறப்பட்டது.', flag: 'முறையிடு', flagged: 'நன்றி, முறையிடப்பட்டது.',
    many: 'நினைவுகள் இங்கே',
  };
  if (matchMedia('(hover: none)').matches) { EN.hint = 'Tap a spot to pin a memory of it'; TA.hint = TA.hint.split(' · ')[0]; }   // a touch screen: one taps, and there is no Esc key
  const t = k => (ta ? TA : EN)[k];
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
  const mine = () => { try { return JSON.parse(store.get('ic-mems') || '[]'); } catch { return []; } };
  const SID = store.get('ic-sid'), YEAR = new Date().getFullYear();

  document.head.insertAdjacentHTML('beforeend', `<style>
  #map.memories .openseadragon-canvas { cursor: copy !important; }
  #mem-hint { top: 80px; left: 50%; transform: translateX(-50%); display: none; font-size: 12px; }
  .mem-pin { width: 14px; height: 14px; border-radius: 50%; background: var(--gold, #e9c46a); border: 2px solid #201e1c; box-shadow: 0 1px 4px rgba(0,0,0,.5);
    cursor: pointer; display: grid; place-items: center; color: #201e1c; font: 700 11px/1 var(--f-text, system-ui); }
  .mem-pin.many { width: auto; min-width: 24px; height: 24px; padding: 0 5px; box-sizing: border-box; border-radius: 999px; }
  .mem-pin.pending { background: #f1e8d2; border-style: dashed; }
  .mem-pin.draft { background: var(--terra, #c8452d); }
  #mem-pop { position: absolute; z-index: 5; display: none; width: 290px; max-height: 60vh; overflow: auto; background: rgba(32,30,28,.96); color: #f1e8d2; border-radius: 8px;
    padding: 10px; font: 13px/1.45 var(--f-text, system-ui); box-shadow: 0 4px 16px rgba(0,0,0,.45); box-sizing: border-box; }
  #mem-pop b { display: block; margin-bottom: 6px; } #mem-pop small { opacity: .7; }
  #mem-pop article + article { border-top: 1px solid #4a4540; margin-top: 8px; padding-top: 8px; }
  #mem-pop p { margin: 0 0 4px; white-space: pre-wrap; overflow-wrap: anywhere; }
  #mem-pop button { font: inherit; font-size: 11px; background: #4a4540; color: #f1e8d2; border: 0; border-radius: 4px; padding: 4px 8px; cursor: pointer; }
  #mem-pop .go { background: #2d6a4f; }
  #mem-pop textarea, #mem-pop input { width: 100%; box-sizing: border-box; font: inherit; background: #1d1b19; color: #f1e8d2; border: 1px solid #4a4540; border-radius: 4px; padding: 5px; margin-bottom: 6px; }
  #mem-pop textarea { height: 76px; resize: vertical; }
  #mem-pop .two { display: flex; gap: 6px; } #mem-pop .two input:last-child { width: 40%; }
  #mem-pop .row { display: flex; justify-content: flex-end; align-items: center; gap: 6px; margin-top: 4px; } #mem-pop .row small { margin-right: auto; }
  </style>`);
  document.body.insertAdjacentHTML('beforeend', `<div id="mem-hint" class="hud">${t('hint')}</div><div id="mem-pop"></div>`);
  const v = window.viewer, map = document.getElementById('map'), hint = document.getElementById('mem-hint'), pop = document.getElementById('mem-pop');
  const W = () => v.world.getItemAt(0).source.dimensions.x * 2;            // AI-layer pixels: the AI layer is twice the drawing
  const toVp = (x, y) => new OpenSeadragon.Point(x / W(), y / W());
  let on = false, items = [], pins = new Map(), drawnAt = 0, draft = null, sayT = 0;

  const say = msg => { hint.textContent = msg; clearTimeout(sayT); sayT = setTimeout(() => { hint.textContent = t('hint'); }, 4000); };

  // ---------------------------------------------------------------- pins, grouped when close together at this zoom
  function draw() {
    for (const el of pins.keys()) v.removeOverlay(el);
    pins = new Map(); drawnAt = v.viewport.getZoom(true);
    if (!on) return;
    const cell = v.viewport.deltaPointsFromPixels(new OpenSeadragon.Point(36, 0), true).x * W(), groups = new Map();
    for (const m of items) {
      const k = Math.floor(m.x / cell) + ',' + Math.floor(m.y / cell);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(m);
    }
    for (const g of groups.values()) {
      const el = document.createElement('div');
      el.className = 'mem-pin' + (g.length > 1 ? ' many' : '') + (g.every(m => m.pending) ? ' pending' : '');
      if (g.length > 1) el.textContent = g.length;
      el.title = g.length > 1 ? `${g.length} ${t('many')}` : g[0].text.slice(0, 60);
      v.addOverlay({ element: el, location: toVp(g.reduce((s, m) => s + m.x, 0) / g.length, g.reduce((s, m) => s + m.y, 0) / g.length), placement: OpenSeadragon.Placement.CENTER });
      pins.set(el, g);
    }
  }
  v.addHandler('animation-finish', () => { if (on && Math.abs(Math.log(v.viewport.getZoom(true) / drawnAt)) > 0.05) draw(); });

  async function load() {
    const r = await fetch('/api/memories').catch(() => null);
    const shown = r && r.ok ? await r.json() : [];
    const own = mine(), ids = new Set(own.map(m => m.id));
    items = shown.map(m => ({ ...m, mine: ids.has(m.id) }));
    for (const m of own) if (!shown.some(s => s.id === m.id)) items.push({ ...m, mine: true, pending: true });
    draw();
  }

  // ---------------------------------------------------------------- the card, and the form for a new memory
  function place(x, y) {
    const p = v.viewport.pixelFromPoint(toVp(x, y), true);
    pop.style.display = 'block';
    pop.style.left = Math.min(innerWidth - pop.offsetWidth - 8, Math.max(8, p.x + 16)) + 'px';
    pop.style.top = Math.min(innerHeight - pop.offsetHeight - 8, Math.max(8, p.y - 20)) + 'px';
  }
  function close() { pop.style.display = 'none'; pop.innerHTML = ''; if (draft) { v.removeOverlay(draft.el); draft = null; } }

  function open(g) {
    const xs = g.map(m => m.x), ys = g.map(m => m.y), spread = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
    if (g.length > 1 && spread > 4 && v.viewport.getZoom() < v.viewport.getMaxZoom() * 0.9) {     // a group: zoom in until it comes apart
      const pad = spread * 0.4 + 40, a = toVp(Math.min(...xs) - pad, Math.min(...ys) - pad), b = toVp(Math.max(...xs) + pad, Math.max(...ys) + pad);
      close(); v.viewport.fitBounds(new OpenSeadragon.Rect(a.x, a.y, b.x - a.x, b.y - a.y)); return;
    }
    close();
    pop.innerHTML = g.map(m => `<article data-id="${esc(m.id)}"><p>${esc(m.text)}</p>${m.name || m.year ? `<small>${esc([m.name, m.year].filter(Boolean).join(' · '))}</small>` : ''}
      <div class="row">${m.pending ? `<small>${t('waiting')}</small>` : ''}${m.mine ? `<button data-a="back">${t('back')}</button>` : `<button data-a="flag">${t('flag')}</button>`}</div></article>`).join('')
      + `<div class="row"><button data-a="close">${t('close')}</button></div>`;
    place(g[0].x, g[0].y);
  }

  function openNew(x, y) {
    close();
    const el = Object.assign(document.createElement('div'), { className: 'mem-pin draft' });
    v.addOverlay({ element: el, location: toVp(x, y), placement: OpenSeadragon.Placement.CENTER });
    draft = { x, y, el };
    pop.innerHTML = `<b>${t('ask')}</b><textarea maxlength="280" placeholder="${esc(t('text'))}"></textarea>
      <div class="two"><input name="name" maxlength="40" placeholder="${esc(t('name'))}"><input name="year" type="number" inputmode="numeric" min="1900" max="${YEAR}" placeholder="${esc(t('year'))}"></div>
      <div class="row"><small class="count">0 / 280</small><button data-a="cancel">${t('cancel')}</button><button data-a="save" class="go">${t('save')}</button></div>`;
    place(x, y); pop.querySelector('textarea').focus();
  }

  async function send(method, path, body) {
    const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => null);
    const data = r ? await r.json().catch(() => null) : null;
    return { ok: !!(r && r.ok), status: r ? r.status : 0, data };
  }

  async function save() {
    const text = pop.querySelector('textarea').value.trim(), name = pop.querySelector('[name=name]').value.trim(), year = pop.querySelector('[name=year]').value;
    if (!text || !draft) return;
    const at = { x: draft.x, y: draft.y };
    const r = await send('POST', '/api/memories', { ...at, text, name, year: year ? +year : null, sid: SID });
    if (!r.ok) { say((r.data && r.data.error && r.data.error.message) || t('fail')); return; }
    const m = { id: r.data.id, ...at, text, name, year: year ? +year : null };
    store.set('ic-mems', JSON.stringify([...mine(), m]));
    items.push({ ...m, mine: true, pending: true });
    close(); draw(); say(t('saved'));
  }

  async function act(a, id) {
    if (a === 'back') {
      const r = await send('DELETE', `/api/memories/${id}`, { sid: SID });
      if (!r.ok && r.status !== 404) { say((r.data && r.data.error && r.data.error.message) || t('fail')); return; }
      store.set('ic-mems', JSON.stringify(mine().filter(m => m.id !== id)));
      items = items.filter(m => m.id !== id); close(); draw(); say(t('taken'));
    }
    if (a === 'flag') {
      const r = await send('POST', `/api/memories/${id}/flags`, { sid: SID });
      if (r.ok && r.data.hidden) { items = items.filter(m => m.id !== id); close(); draw(); }
      const b = pop.querySelector(`[data-id="${CSS.escape(id)}"] [data-a="flag"]`); if (b) b.disabled = true;
      say(r.ok ? t('flagged') : (r.data && r.data.error && r.data.error.message) || t('fail'));
    }
  }

  pop.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const a = b.dataset.a, art = b.closest('article');
    if (a === 'save') save();
    else if (a === 'cancel' || a === 'close') close();
    else if (art) act(a, art.dataset.id);
  });
  pop.addEventListener('input', e => { if (e.target.tagName === 'TEXTAREA') pop.querySelector('.count').textContent = `${e.target.value.length} / 280`; });
  pop.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.stopPropagation(); close(); }
    if (e.key === 'Enter' && !e.shiftKey && draft && e.target.tagName !== 'BUTTON') { e.preventDefault(); save(); }
  });
  addEventListener('keydown', e => { if (on && e.key === 'Escape' && pop.style.display === 'block') close(); });

  v.addHandler('canvas-click', e => {
    if (!on || !e.quick || map.classList.contains('reporting')) return;     // Report, when on too, takes the click
    e.preventDefaultAction = true;
    const pin = e.originalEvent.target.closest('.mem-pin');
    if (pin) { if (pins.has(pin)) open(pins.get(pin)); return; }
    if (e.originalEvent.target.closest('.pin')) return;                      // a place's pin opens that place
    if (pop.style.display === 'block') { close(); return; }                  // a click away closes the card first
    const vp = v.viewport.pointFromPixel(e.position);
    openNew(Math.round(vp.x * W()), Math.round(vp.y * W()));
  });

  window.icMemories = x => {
    on = x; map.classList.toggle('memories', on); hint.style.display = on ? 'block' : 'none';
    if (on) load(); else { close(); draw(); }
  };
})();
