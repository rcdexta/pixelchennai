// My reports: what became of the faults this browser flagged, each as a small postmortem. report.js loads this file only
// in a browser that has reported (localStorage ic-reported): some seconds after the map opens, or as a report is saved.
// It asks POST /api/issues/mine once, with the browser's own id in the body, and the server answers that browser's
// reports and nobody else's. An outcome this browser hasn't been told of (localStorage ic-rep-seen) gets one toast.
(() => {
  const ta = document.documentElement.lang === 'ta', ui = window.icUi, kind = window.icT;
  if (!ui) return;                   // an older viewer.js, as a release rolls out: no dock to open, so no My reports this visit
  const EN = {
    title: 'My reports', lead: 'What became of the faults you flagged. Only this browser sees this list.', close: 'Close',
    waiting: 'Still waiting: the map has not looked yet', working: 'The map is looking at it now',
    redrawn: 'Fixed: the map repainted this spot', no_fault: 'Looked at: no fault found', skipped: 'Left for a person',
    failed: 'Not fixed yet: left for a person', saw: 'What the map saw', show: 'Show on map', spot: 'Your report',
    none: 'No reports from this browser yet.', newsFixed: 'The map fixed a fault you reported', news: 'The map looked at a fault you reported',
  };
  const TA = {
    title: 'என் புகார்கள்', lead: 'நீங்கள் குறித்த பிழைகளுக்கு என்ன ஆனது என்பது இங்கே. இந்தப் பட்டியல் இந்த உலாவியில் மட்டுமே தெரியும்.', close: 'மூடு',
    waiting: 'காத்திருக்கிறது: வரைபடம் இன்னும் பார்க்கவில்லை', working: 'வரைபடம் இப்போது இதைப் பார்க்கிறது',
    redrawn: 'சரிசெய்யப்பட்டது: வரைபடம் இந்த இடத்தை மீண்டும் வரைந்தது', no_fault: 'பார்க்கப்பட்டது: பிழை எதுவும் தென்படவில்லை', skipped: 'ஒருவர் பார்ப்பதற்காக விடப்பட்டது',
    failed: 'இன்னும் சரிசெய்யப்படவில்லை: ஒருவர் பார்ப்பதற்காக விடப்பட்டது', saw: 'வரைபடம் கண்டது', show: 'வரைபடத்தில் காட்டு', spot: 'உங்கள் புகார்',
    none: 'இந்த உலாவியிலிருந்து இன்னும் புகார் எதுவும் இல்லை.', newsFixed: 'நீங்கள் குறித்த பிழையை வரைபடம் சரிசெய்தது', news: 'நீங்கள் குறித்த பிழையை வரைபடம் பார்த்தது',
  };
  const t = k => (ta ? TA : EN)[k];
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
  const SID = store.get('ic-sid'), Q = document.currentScript.dataset.q || '';
  const DONE = ['redrawn', 'no_fault', 'skipped', 'failed'];              // the outcomes that are news; waiting and working are not

  document.head.insertAdjacentHTML('beforeend', `<style>
  #rep-hint.mine { width: max-content; max-width: calc(100vw - 2 * var(--gap)); text-align: center; }
  #rep-hint .pillbtn { height: 24px; margin: -2px -6px -2px 10px; padding: 0 10px; font-size: 12px; vertical-align: middle; }
  .rep-list { display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; }
  .rep { padding: 12px; border-radius: 10px; background: var(--ink-2); }
  .rep-o { display: flex; align-items: baseline; gap: 8px; font-weight: 600; font-size: 14.5px; line-height: 1.3; }
  .rep-o i { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--cream-3); transform: translateY(-1px); }
  .rep-o.redrawn i, .rep-o.working i { background: var(--gold); } .rep-o.working i { animation: live 2.4s var(--ease) infinite; }
  .rep p { margin: 4px 0 0; font-size: 13px; color: var(--cream-2); overflow-wrap: anywhere; }
  .rep .rep-n { color: var(--cream); white-space: pre-wrap; }
  .rep p.rep-w { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--line); } .rep-w b { display: block; font-weight: 600; font-size: 12px; }
  .rep .pillbtn { margin-top: 10px; }
  html[lang="ta"] .rep-o, html[lang="ta"] .rep p { line-height: 1.6; }
  .toast.act { padding: 0; width: max-content; max-width: calc(100vw - 2 * var(--gap)); } .toast.act.show { pointer-events: auto; }
  .toast.act:not(.show) { visibility: hidden; transition: opacity .25s var(--ease), transform .35s var(--ease), visibility 0s .35s; }   /* faded out, its button leaves the Tab order */
  .toast.act button { padding: 9px 16px; border-radius: 999px; font-weight: 600; } .toast.act button::after { content: '›'; margin-left: 8px; }
  </style>`);
  const hint = document.getElementById('rep-hint'), dock = document.querySelector('.dock');
  const btn = hint.appendChild(Object.assign(document.createElement('button'), { type: 'button', className: 'pillbtn', textContent: t('title'), hidden: true }));
  let list = [];

  async function load() {
    const r = await fetch('/api/issues/mine' + Q, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sid: SID }) }).catch(() => null);
    if (!r || !r.ok) return false;
    list = await r.json(); btn.hidden = !list.length; hint.classList.toggle('mine', list.length > 0); if (list.length) store.set('ic-reported', '1');
    return true;
  }
  const seen = () => { try { return JSON.parse(store.get('ic-rep-seen')) || {}; } catch { return {}; } };
  const looked = () => store.set('ic-rep-seen', JSON.stringify(Object.fromEntries(list.filter(r => DONE.includes(r.outcome)).map(r => [r.id, r.outcome]))));
  function news() {                  // one quiet toast for the outcomes this browser hasn't been told of, once it is looking
    const was = seen(), fresh = list.filter(r => DONE.includes(r.outcome) && was[r.id] !== r.outcome);
    if (!fresh.length) return;
    if (document.hidden) return document.addEventListener('visibilitychange', news, { once: true });
    ui.toast(t(fresh.some(r => r.outcome === 'redrawn') ? 'newsFixed' : 'news'), open); looked();
  }

  const when = s => new Date(s).toLocaleString(ta ? 'ta-IN' : 'en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  function draw() {                  // the panel, in the viewer's dock (a bottom sheet on phones)
    ui.dock('reports', `<div class="dock-h"><h2${ta ? ' lang="ta"' : ''}>${t('title')}<span lang="${ta ? 'en' : 'ta'}">${(ta ? EN : TA).title}</span></h2>
      <button class="icon-btn" type="button" data-act="close" aria-label="${t('close')}">${ui.icon('x')}</button></div>
      <div class="dock-body reps"><p class="lead">${t(list.length ? 'lead' : 'none')}</p><ol class="rep-list">${list.map(r => `<li class="rep">
        <b class="rep-o ${esc(r.outcome)}"><i aria-hidden="true"></i>${t(r.outcome) || esc(r.outcome)}</b>
        <p>${esc(kind(r.kind))} · ${when(r.at)}</p>${r.note ? `<p class="rep-n">${esc(r.note)}</p>` : ''}
        ${r.what ? `<p class="rep-w"><b>${t('saw')}${r.done_at ? ' · ' + when(r.done_at) : ''}</b><span lang="en">${esc(r.what)}</span></p>` : ''}
        <button class="pillbtn" type="button" data-rep="${esc(r.id)}">${ui.icon('target')}${t('show')}</button></li>`).join('')}</ol></div>`);
    looked();
  }
  async function fresh() {           // ask again; an open panel is drawn again only when the answer has changed
    const was = JSON.stringify(list);
    if (await load() && JSON.stringify(list) !== was && !dock.hidden && dock.querySelector('.reps')) draw();
  }
  function open() {                  // drawn at once from the last answer, then brought up to date
    const tb = document.querySelector('[data-tool="report"]');
    if (tb && tb.getAttribute('aria-pressed') === 'true') tb.click();     // reporting ends, so a click on the map only looks
    draw(); dock.querySelector('.icon-btn').focus({ preventScroll: true });
    document.querySelectorAll('.toast.act').forEach(el => el.classList.remove('show'));   // its news is on the panel now
    fresh();
  }
  btn.onclick = open;
  dock.addEventListener('click', e => {
    const b = e.target.closest('[data-rep]'), r = b && list.find(x => x.id === b.dataset.rep);
    if (r) ui.pick({ kind: 'report', title: `${t('spot')} · ${kind(r.kind)}`, x: r.x / 2, y: r.y / 2, z: 1 });   // the drawing's pixels are half the art's
  });

  window.icMine = fresh;             // report.js: another report was saved
  load().then(ok => { if (ok) news(); });
})();
