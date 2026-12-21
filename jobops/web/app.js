'use strict';
/* Flare dashboard. Plain JavaScript, no build step. Everything shown here comes from the
   local Flare engine at 127.0.0.1; job text from websites is always escaped before display. */

const TOKEN = document.querySelector('meta[name="jobops-token"]').content;
const OSN = /Win/.test(navigator.platform) ? 'Windows' : /Mac/.test(navigator.platform) ? 'Mac' : 'computer';
const OS_OWN = { Windows: 'Windows\u2019', Mac: 'your Mac\u2019s', computer: 'your computer\u2019s' }[OSN];
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const S = { state: null, settings: null, profile: null, sys: null, feed: [], route: '', wiz: 0, qsel: {}, appsTab: 'all', appsQ: '' };

async function api(path, { method = 'GET', body, raw, headers = {} } = {}) {
  const h = { 'X-Flare-Token': TOKEN, ...headers };
  let b = body;
  if (body !== undefined && !raw) { h['Content-Type'] = 'application/json'; b = JSON.stringify(body); }
  const r = await fetch(path, { method, headers: h, body: b });
  const ct = r.headers.get('Content-Type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.error) || `Request failed (${r.status})`);
  return data;
}
const fileUrl = (id, kind) => `/api/jobs/${id}/file?kind=${kind}&t=${encodeURIComponent(TOKEN)}`;

/* ------------------------------------------------------------------ small UI kit */
function toast(msg, err = false) {
  const el = document.createElement('div');
  el.className = 'toast' + (err ? ' err' : '');
  el.textContent = msg;
  $('#toasts').append(el);
  setTimeout(() => el.remove(), err ? 7000 : 3800);
}
function modal(html, { wide = false } = {}) {
  const root = $('#modal-root');
  root.innerHTML = `<div class="modal-bg" role="dialog" aria-modal="true"><div class="modal ${wide ? 'wide' : ''}">${html}</div></div>`;
  const close = () => { root.innerHTML = ''; };
  root.querySelector('.modal-bg').addEventListener('click', e => { if (e.target.classList.contains('modal-bg')) close(); });
  root.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', close));
  const f = root.querySelector('input, button, textarea, select'); if (f) f.focus();
  return { el: root.querySelector('.modal'), close };
}
function confirmBox(title, text, okLabel = 'Continue', danger = false) {
  return new Promise(res => {
    const m = modal(`<h2>${esc(title)}</h2><p class="muted">${text}</p>
      <div class="row" style="justify-content:flex-end"><button class="btn ghost" data-close>Cancel</button>
      <button class="btn ${danger ? 'danger' : 'pri'}" id="ok">${esc(okLabel)}</button></div>`);
    m.el.querySelector('#ok').onclick = () => { m.close(); res(true); };
    m.el.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => res(false)));
  });
}
const busy = (btn, on, label) => { if (!btn) return; if (on) { btn.dataset.l = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spin"></span>${label ? ' ' + esc(label) : ''}`; } else { btn.disabled = false; if (btn.dataset.l) btn.innerHTML = btn.dataset.l; } };
const ago = ts => { if (!ts) return 'never'; const s = Date.now() / 1000 - ts; if (s < 60) return 'just now'; if (s < 3600) return `${Math.floor(s / 60)} min ago`; if (s < 86400) return `${Math.floor(s / 3600)} h ago`; return `${Math.floor(s / 86400)} d ago`; };
const until = ts => { const s = ts - Date.now() / 1000; if (s <= 60) return 'soon'; if (s < 3600) return `in ${Math.round(s / 60)} min`; return `in ${(s / 3600).toFixed(1)} h`; };
const clock = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const day = ts => ts ? new Date(ts * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + clock(ts) : '';
const money = n => n ? '$' + Math.round(n / 1000) + 'k' : '';
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const sw = (id, on, attrs = '') => `<label class="switch"><input type="checkbox" id="${id}" ${on ? 'checked' : ''} ${attrs}><span></span></label>`;
const TPL_PREV = {
  ats: '<div style="font:700 12px Arial;color:#000">JORDAN SAMPLE</div><div style="font-size:6px;color:#333">Phoenix, AZ · jordan@example.com</div><i style="width:30%;background:#000;margin-top:4px"></i><i style="width:96%;background:#bbb"></i><i style="width:88%;background:#bbb"></i><i style="width:30%;background:#000;margin-top:3px"></i><i style="width:94%;background:#bbb"></i><i style="width:84%;background:#bbb"></i>',
  classic: '<div style="text-align:center;font:700 13px Georgia;color:#1b1f24">Jordan Sample</div><div style="text-align:center;font-size:6px;color:#6b7580">Operations Manager · Phoenix, AZ</div><div style="height:1px;background:#1b1f24;margin:3px 0"></div><i style="width:35%;background:#1b1f24"></i><i style="width:95%"></i><i style="width:88%"></i><i style="width:35%;background:#1b1f24;margin-top:3px"></i><i style="width:90%"></i><i style="width:80%"></i>',
  modern: '<div style="display:flex;gap:8px;height:100%;margin:-4px"><div style="width:34%;background:#1f5f5b;border-radius:3px;padding:6px;display:flex;flex-direction:column;gap:4px"><div style="font:700 8px sans-serif;color:#fff">Jordan Sample</div><i style="width:80%;background:#8cc9c4"></i><i style="width:60%;background:#8cc9c4"></i><i style="width:70%;background:#8cc9c4;margin-top:6px"></i></div><div style="flex:1;display:flex;flex-direction:column;gap:4px"><i style="width:50%;background:#1f5f5b"></i><i style="width:95%"></i><i style="width:85%"></i><i style="width:50%;background:#1f5f5b;margin-top:4px"></i><i style="width:92%"></i></div></div>',
  compact: '<div style="display:flex;justify-content:space-between"><span style="font:700 12px sans-serif;color:#1b1f24">Jordan Sample</span><span style="font-size:6px;color:#6b7580">jordan@example.com</span></div><div style="height:2px;background:#2b5bd7"></div><i style="width:28%;background:#2b5bd7;height:4px"></i><i style="width:96%;height:4px"></i><i style="width:90%;height:4px"></i><i style="width:94%;height:4px"></i><i style="width:28%;background:#2b5bd7;height:4px;margin-top:2px"></i><i style="width:92%;height:4px"></i><i style="width:88%;height:4px"></i>',
};
const TPL_SUB = { ats: 'Safest for application systems', classic: 'Serif, traditional', modern: 'Sidebar for skills', compact: 'Fits more on one page' };

/* ------------------------------------------------------------------ light / dark */
const SUN = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></svg>';
const MOON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z"/></svg>';
const darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : { matches: false, addEventListener() {} };
let themePref = (() => { try { return localStorage.getItem('jobops-theme') || 'auto'; } catch (e) { return 'auto'; } })();
const isDark = () => themePref === 'dark' || (themePref === 'auto' && darkQuery.matches);
function applyTheme() {
  document.documentElement.dataset.theme = isDark() ? 'dark' : 'light';
  const b = document.getElementById('themebtn');
  if (b) { b.innerHTML = isDark() ? SUN : MOON; const l = isDark() ? 'Switch to light mode' : 'Switch to dark mode'; b.setAttribute('aria-label', l); b.title = l; }
}
function setTheme(pref, save = true) {
  themePref = pref;
  try { localStorage.setItem('jobops-theme', pref); } catch (e) { /* the saved setting below still remembers it */ }
  applyTheme();
  if (save) api('/api/settings', { method: 'PUT', body: { theme: pref } }).then(s => { S.settings = s; }).catch(() => {});
  $$('[data-act="pickTheme"]').forEach(b => { const on = b.dataset.t === pref; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
}
darkQuery.addEventListener && darkQuery.addEventListener('change', applyTheme);
applyTheme();

/* ------------------------------------------------------------------ plain words */
const STATUS = {
  applied: ['Sent', 'green'], interview: ['Interview!', 'green'], practiced: ['Practice (not sent)', 'accent'],
  queued: ['Waiting in line', ''], applying: ['Applying now', 'accent'], new: ['Waiting in line', ''],
  needs_answer: ['Needs your answer', 'amber'], review: ['Check the resume', 'amber'], needs_action: ['Needs you', 'amber'],
  skipped: ['Not a good fit', ''], error: ['Couldn\u2019t finish', 'red'],
};
const pill = st => { const [l, c] = STATUS[st] || [st, '']; return `<span class="pill ${c}">${esc(l)}</span>`; };
const OK = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';
const head = (title, text) => `<div class="page-head"><h1>${title}</h1>${text ? `<p>${text}</p>` : ''}</div>`;
const csv = s => (s || '').split(',').map(x => x.trim()).filter(Boolean);
const lines = id => ($(id)?.value || '').split('\n').map(x => x.trim()).filter(Boolean);
const toNum = v => parseInt(String(v || '0').replace(/\D/g, '')) || 0;

/* ------------------------------------------------------------------ top bar */
const NAV = [['home', 'Home'], ['resume', 'My resume'], ['where', 'Where to apply'], ['questions', 'Questions'], ['applications', 'My applications'], ['settings', 'Settings']];
const ALIAS = { live: 'home', discover: 'where', companies: 'where' };

function renderNav() {
  const st = S.state || { counts: {} };
  if (S.route === 'welcome' || S.route === 'tutorial') { $('#navlinks').innerHTML = ''; $('#toppill').innerHTML = ''; return; }
  const q = st.counts?.needs_answer || 0;
  $('#navlinks').innerHTML = NAV.map(([r, l]) => {
    const on = S.route === r || (r === 'applications' && S.route === 'job');
    return `<a href="#/${r}" class="${on ? 'on' : ''}" ${on ? 'aria-current="page"' : ''}>${l}${r === 'questions' && q ? ` <span class="count" aria-label="${q} waiting">${q}</span>` : ''}</a>`;
  }).join('');
  $('#toppill').innerHTML = !st.running ? '<span class="pill">Stopped</span>' : st.paused ? '<span class="pill amber">Paused</span>' : '<span class="pill green">Running</span>';
}

/* ------------------------------------------------------------------ router */
const VIEWS = { tutorial: tutorialView };
async function go() {
  const h = location.hash.replace(/^#\/?/, '') || '';
  let [r, arg] = h.split('/');
  if (ALIAS[r]) { location.hash = '#/' + ALIAS[r]; return; }
  if (!S.settings) await loadBasics();
  if (!S.settings.setup_done && r !== 'welcome') { location.hash = '#/welcome'; return; }
  if (!r || (r === 'welcome' && S.settings.setup_done && S.wiz !== 6)) { location.hash = '#/home'; return; }
  S.route = r; S.arg = arg;
  renderNav(); renderAttn();
  const v = VIEWS[r] || VIEWS.home;
  const view = $('#view');
  try { await v(view, arg); } catch (e) { view.innerHTML = `<div class="note red">${esc(e.message)}</div>`; }
  view.focus({ preventScroll: true });
}
window.addEventListener('hashchange', go);
async function loadBasics() {
  [S.settings, S.profile, S.state] = await Promise.all([api('/api/settings'), api('/api/profile'), api('/api/state')]);
  if (S.settings.theme && S.settings.theme !== themePref) setTheme(S.settings.theme, false);
}
let ES = null;
function connect() {
  if (ES) ES.close();
  const es = ES = new EventSource(`/api/stream?t=${encodeURIComponent(TOKEN)}&n=${canPop() ? 1 : 0}`);
  es.addEventListener('attention', e => onAttention(JSON.parse(e.data)));
  es.addEventListener('hello', e => { S.sid = JSON.parse(e.data).sid; });
  es.addEventListener('scan_done', e => onScanDone(JSON.parse(e.data)));
  es.addEventListener('state', e => { S.state = JSON.parse(e.data); renderNav(); renderAttn(S.attnFresh && needs().length ? S.attnFresh : null); if (S.route === 'home') homeParts(); if (S.route === 'where') findParts(); });
  es.addEventListener('event', e => { const d = JSON.parse(e.data); S.feed.unshift(d); S.feed = S.feed.slice(0, 40); if (S.route === 'home') feedPart(); });
  es.onerror = () => { es.close(); if (ES === es) setTimeout(connect, 2500); };
}

/* ------------------------------------------------------------------ "Flare needs you" */
const popsSupported = () => 'Notification' in window;
const canPop = () => popsSupported() && Notification.permission === 'granted' && S.settings?.notify !== false;
function onAttention(a) {
  S.attnHidden = '';           // something new: show the bar again even if it was closed
  renderAttn(a);
  const away = document.hidden || !document.hasFocus();
  if (away && canPop()) {
    try {
      const n = new Notification(a.title, { body: `${a.text}\nClick here to ${a.button.toLowerCase()}.`, tag: 'jobops-' + a.kind, renotify: true, requireInteraction: true });
      n.onclick = () => { window.focus(); location.hash = '#/' + a.route; n.close(); };
    } catch (e) { /* the server's own pop-up is the backup */ }
  }
}
function onScanDone(sum) {
  const bits = [sum.sent && `${sum.sent} sent`, sum.practice && `${plural(sum.practice, 'practice run')}`, sum.needs_you && `${sum.needs_you} need you`].filter(Boolean);
  const body = bits.length ? bits.join(', ') + '.' : 'Nothing new to apply to right now.';
  toast('Scan complete. ' + body);
  if ((document.hidden || !document.hasFocus()) && canPop()) {
    try { const n = new Notification('Flare scan complete', { body: body + '\nClick here to see the results.', tag: 'jobops-scan' }); n.onclick = () => { window.focus(); location.hash = '#/home'; n.close(); }; } catch (e) { }
  }
}
const waitingSignin = () => (S.state?.workers || []).some(w => w.state === 'signin');
function needs() {
  const c = S.state?.counts || {};
  const out = [];
  if (waitingSignin()) out.push(['LinkedIn is waiting for you to sign in', 'home', 'See what to do']);
  if (c.needs_answer) out.push([`${plural(c.needs_answer, 'question')} need${c.needs_answer === 1 ? 's' : ''} your answer`, 'questions', 'Answer now']);
  if (c.review) out.push([`${plural(c.review, 'resume')} ${c.review === 1 ? 'is' : 'are'} waiting for you to check`, 'applications/review', 'Check it']);
  if (c.needs_action) out.push([`${plural(c.needs_action, 'job')} need${c.needs_action === 1 ? 's' : ''} you to do something (usually an email link)`, 'applications/needs', 'See what to do']);
  return out;
}
function renderAttn(fresh) {
  const el = $('#attn'); if (!el) return;
  const list = needs();
  const sig = list.map(x => x[0]).join('|');
  // the newest alert leads; otherwise the first thing still waiting
  const top = fresh ? { head: fresh.title, sub: fresh.text, route: fresh.route, btn: fresh.button }
    : list[0] ? { head: list[0][0], sub: '', route: list[0][1], btn: list[0][2] } : null;
  const onPage = r => (S.route === 'home' && r === 'home') || (S.route === 'questions' && r === 'questions') || ((S.route === 'applications' || S.route === 'job') && r.startsWith('applications'));
  if (!top || S.route === 'welcome' || S.route === 'tutorial' || (!fresh && S.attnHidden === sig) || onPage(top.route)) { el.classList.add('hide'); el.innerHTML = ''; S.attnFresh = null; return; }
  if (fresh) S.attnFresh = fresh;
  const others = list.filter(x => x[1] !== top.route).map(x => x[0]);
  el.innerHTML = `<div class="attn-in"><div class="msg"><b>${esc(fresh ? top.head : 'Flare needs you: ' + top.head)}</b>${top.sub ? `<span>${esc(top.sub)}</span>` : ''}${others.length ? `<span style="display:block">Also: ${esc(others.join('; '))}.</span>` : ''}</div>
    <a class="btn pri sm" href="#/${top.route}" data-act="goAttn">${esc(top.btn)}</a><button class="x" data-act="hideAttn" data-sig="${esc(sig)}">Later</button></div>`;
  el.classList.remove('hide');
}
async function askPops() {
  if (!popsSupported() || Notification.permission !== 'default') return Notification.permission;
  const r = await Notification.requestPermission();
  if (r === 'granted') {
    connect();
    try { new Notification('Pop-ups are on', { body: 'Flare will tell you here whenever it needs you.', tag: 'jobops-test' }); } catch (e) { }
  }
  return r;
}

/* ================================================================== HOME */
VIEWS.home = async (v) => {
  const ev = await api('/api/events');
  S.feed = ev.map(e => ({ ts: e.ts, kind: e.kind, text: e.text, job_id: e.job_id }));
  v.innerHTML = `
  <section class="card big hero" id="hero"></section>
  <section class="card"><h2>Things you need to do</h2><div id="todo"></div></section>
  <div class="grid g3" id="nums"></div>
  <section class="card"><h2>What the bots are doing</h2><div id="now"></div></section>
  <section class="card"><div class="ch"><h2>Latest activity</h2><a href="#/applications">See all my applications</a></div><div id="feed"></div></section>`;
  homeParts(); feedPart();
};
function homeParts() {
  const st = S.state; if (!st || !$('#hero')) return;
  const c = st.counts;
  let h;
  const ls = st.last_scan;
  const stage = () => {
    const sc = st.scan || {};
    if (!sc.watch_done) return 'Checking your companies for new jobs.';
    if (!sc.scout_done && st.linkedin.enabled) return 'Searching LinkedIn for jobs that fit.';
    return c.queued ? `Applying to ${plural(c.queued, 'job')} in line.` : 'Finishing up.';
  };
  if (!st.has_resume) h = `<h1>Welcome! First, add your resume.</h1><p>Flare uses it to fill out applications for you.</p><div class="row"><a class="btn pri huge" href="#/resume">Add my resume</a></div>`;
  else if (st.stopping) h = `<h1>Stopping…</h1><p>The bots are finishing the page they're on and closing their browser windows. This takes a few seconds.</p>
    <div class="row"><button class="btn pri huge" disabled><span class="spin"></span> Closing the bots</button></div>`;
  else if (!st.running && ls) h = `<h1>Scan complete.</h1>
    <p>${ls.note ? esc(ls.note) + '. ' : ''}Finished ${ago(ls.ts)} after ${plural(ls.minutes, 'minute')}. The bot windows are closed.</p>
    <div class="grid g4">${[[ls.found, 'new jobs found'], [st.practice ? ls.practice : ls.sent, st.practice ? 'practice runs' : 'applications sent'], [ls.needs_you, 'need you'], [ls.skipped, 'not a good fit']]
      .map(([n, l]) => `<div class="num-card"><b>${n || 0}</b><span>${l}</span></div>`).join('')}</div>
    <div class="row"><button class="btn pri huge" data-act="start">Start a new scan</button>${ls.needs_you ? '<a class="btn" href="#/questions">Answer what\u2019s waiting</a>' : ''}<a class="btn ghost" href="#/applications">See my applications</a></div>`;
  else if (!st.running) h = `<h1>Flare is ready.</h1><p>Press the button and Flare checks your companies and LinkedIn, applies to the jobs that fit, then stops and tells you what it did.</p>
    <div class="row"><button class="btn pri huge" data-act="start">Start scan</button></div>`;
  else if (st.paused) h = `<h1>Flare is paused.</h1><p>Nothing is being filled out right now.</p>
    <div class="row"><button class="btn pri huge" data-act="resume">Continue</button><button class="btn" data-act="stop">Stop</button></div>`;
  else h = `<h1>Flare is scanning for you.</h1><p>${stage()} You can leave this window open and use your computer normally.</p>
    <div class="row"><button class="btn huge" data-act="pause">Pause</button><button class="btn ghost" data-act="stop">Stop</button></div>`;
  if (waitingSignin()) h = `<h1>Sign in to LinkedIn to continue.</h1>
    <p>LinkedIn is asking for your email and password. Use the browser window Flare opened. <b>It stays open until you're done</b>, then the scan keeps going by itself.</p>
    <p class="small muted">Leave “Keep me logged in” checked so you don't have to do this every time. If signing in with Google doesn't work there, use your LinkedIn email and password. Flare never sees or saves your password.</p>
    <div class="row"><button class="btn pri huge" data-act="liShow">Show me the window</button><button class="btn" data-act="liSkip">Skip LinkedIn this time</button><button class="btn ghost" data-act="stop">Stop</button></div>`;
  if (st.has_resume) h += st.practice
    ? `<div class="note accent"><span class="grow"><b>Practice mode is on.</b> Flare fills out applications but does <b>not</b> send them, so you can check its work first.</span><button class="btn sm" data-act="golive">Start sending for real</button></div>`
    : `<div class="note green"><span class="grow"><b>Applications are being sent for real.</b></span><button class="btn sm ghost" data-act="gopractice">Go back to practice mode</button></div>`;
  if (st.has_resume && popsSupported() && Notification.permission === 'default' && S.settings?.notify !== false)
    h += `<div class="note amber"><span class="grow"><b>Don't miss anything.</b> Turn on pop-ups and Flare will tell you when it needs you, even if you're in another app.</span><button class="btn sm pri" data-act="popsOn">Turn on pop-ups</button></div>`;
  if (!st.running && !st.stopping && !ls && S.settings && !S.settings.tutorial_seen)
    h += `<div class="note"><span class="grow"><b>New here?</b> Try a 2-minute pretend scan first. Nothing is sent.</span><button class="btn sm" data-act="tutOpen">Show me how it works</button><button class="btn sm ghost" data-act="tutHide">No thanks</button></div>`;
  $('#hero').innerHTML = h;

  const todo = [];
  if (!st.has_resume) todo.push(['Add your resume', 'This is the first step.', '#/resume', 'Add resume']);
  else if (!st.companies && !st.linkedin.enabled) todo.push(['Choose where to apply', 'Tell Flare what jobs you want and which companies to check.', '#/where', 'Choose']);
  if (c.needs_answer) todo.push([`Answer ${plural(c.needs_answer, 'question')}`, 'Some applications asked something Flare doesn\u2019t know. You only answer each one once.', '#/questions', 'Answer']);
  if (c.review) todo.push([`Check ${plural(c.review, 'resume')}`, 'You asked to see each resume before it\u2019s sent.', '#/applications/review', 'Check']);
  if (c.needs_action) todo.push([`${plural(c.needs_action, 'job')} need${c.needs_action === 1 ? 's' : ''} you`, 'Usually this means clicking a link in your email.', '#/applications/needs', 'See']);
  for (const [src, untilTs] of Object.entries(st.blocked || {})) todo.push([`${esc(src)} asked "are you human?"`, `Flare never tries to get past these. It will try ${esc(src)} again at ${clock(untilTs)}.`, '', '']);
  $('#todo').innerHTML = todo.length ? todo.map(([t, sub, href, btn]) => `<div class="todo"><div class="t">${t}<span>${sub}</span></div>${href ? `<a class="btn pri" href="${href}">${btn}</a>` : ''}</div>`).join('')
    : `<div class="ok-line">${OK} Nothing right now. You're all set.</div>`;

  $('#nums').innerHTML = [[c.applied_today, `sent today <span class="dim">(limit ${c.cap})</span>`], [c.queued, 'jobs waiting in line'], st.practice ? [c.practiced, 'practice runs to check'] : [c.applied, 'sent in total']]
    .map(([n, l]) => `<div class="num-card"><b>${n || 0}</b><span>${l}</span></div>`).join('');

  const ws = st.workers || [];
  const say = wk => {
    if (wk.state === 'working') return `Filling out an application: <b>${esc(wk.company || '')}</b>${wk.title ? ' \u2013 ' + esc(wk.title) : ''}`;
    return ({ cooldown: 'Taking a short break between jobs (this keeps your accounts safe)', idle: 'Looking for the next job', paused: 'Paused', capped: 'Done for today: the daily limit was reached',
      starting: 'Getting ready', signin: 'Waiting for you to sign in to LinkedIn', retiring: 'Finishing up', error: 'Stopped because of a problem' })[wk.state] || esc(wk.state);
  };
  $('#now').innerHTML = !st.running ? `<p class="muted">Nothing is running. ${st.has_resume ? 'Press <b>Start scan</b> at the top.' : ''}</p>`
    : ws.length ? ws.map(wk => `<div class="bot-line"><b>Bot ${wk.n}</b><span>${say(wk)}</span></div>`).join('') : '<p class="muted"><span class="spin"></span> Starting…</p>';
}
function feedPart() {
  const el = $('#feed'); if (!el) return;
  el.innerHTML = S.feed.length ? S.feed.slice(0, 8).map(e => `<div class="feed-line"><span class="tm">${clock(e.ts)}</span>${e.job_id ? `<a href="#/job/${e.job_id}">${esc(e.text)}</a>` : `<span>${esc(e.text)}</span>`}</div>`).join('')
    : '<p class="muted">Nothing yet. Things show up here once Flare starts.</p>';
}

/* ================================================================== WHERE TO APPLY */
VIEWS.where = async (v) => {
  const [d, cs, s] = await Promise.all([api('/api/discover'), api('/api/companies'), api('/api/settings')]);
  S.settings = s;
  v.innerHTML = `
  ${head('Where to apply', 'Two steps: tell Flare what job you want, then which companies to check.')}
  <section class="card"><div class="row"><span class="step-n">1</span><h2>What job do you want?</h2></div>
    <label class="f">Job titles <span class="hint">One per line. Example: Medical Assistant</span><textarea class="in" id="d-titles" rows="4">${esc((d.titles || []).join('\n'))}</textarea></label>
    <div class="grid g2">
      <label class="f">City <span class="hint">Example: Phoenix, AZ</span><input class="in" id="d-locs" value="${esc((d.locations || []).join(', '))}"></label>
      <label class="f">Lowest yearly pay you'd take <span class="hint">Leave empty if you're not sure</span><input class="in" id="d-floor" inputmode="numeric" placeholder="Example: 50000" value="${d.salary_floor || ''}"></label>
    </div>
    <label class="check"><input type="checkbox" id="d-remote" ${d.remote_ok ? 'checked' : ''}>Work-from-home jobs are OK too</label>
    <details class="more" style="border-style:dashed"><summary>Things to avoid <span>(optional)</span></summary><div class="body">
      <label class="f">Never apply to these companies <span class="hint">Separate with commas. Put your current job here.</span><input class="in" id="d-exco" value="${esc((s.exclude_companies || []).join(', '))}"></label>
      <label class="f">Skip jobs with these words in the title <span class="hint">Separate with commas. Example: senior, manager</span><input class="in" id="d-excl" value="${esc((d.exclude_words || []).join(', '))}"></label>
    </div></details>
    <div class="row"><button class="btn pri" data-act="savesearch">Save</button></div>
  </section>
  <section class="card"><div class="row"><span class="step-n">2</span><h2>Which companies?</h2></div>
    <p class="muted">Go to a company's website, find their <b>Careers</b> or <b>Jobs</b> page, and paste that link here. Or just type the company's name.</p>
    <div class="row"><input class="in" id="c-add" placeholder="Paste a link or type a company name" style="flex:1;min-width:260px" aria-label="Company link or name"><button class="btn pri" data-act="addsmart">Add</button></div>
    ${S.state?.ai ? `<div class="note"><span class="grow">Not sure which companies? Flare can find ones that hire people like you.</span><button class="btn sm" data-act="discover" id="discbtn">Find companies for me</button></div><div id="disc-state"></div>`
      : `<p class="small muted">Tip: Flare can also find companies for you if you add an AI key in <a href="#/settings">Settings</a>. You don't need one.</p>`}
    <div id="colist">${coList(cs)}</div>
    ${cs.length ? '<div class="row"><button class="btn sm" data-act="watchnow">Check these companies for new jobs now</button><span class="small muted">Flare also checks them by itself every hour.</span></div>' : ''}
  </section>`;
  findParts();
  $('#c-add').onkeydown = e => { if (e.key === 'Enter') ACT.addsmart($('[data-act="addsmart"]')); };
};
const coList = cs => cs.length ? cs.map(c => `<div class="list-row"><div class="t"><b>${esc(c.name)}</b>
    <span>${c.status && c.status.startsWith('error') ? 'Couldn\u2019t check this one. Try removing it and adding it again.' : `${plural(c.open_jobs || 0, 'open job')} \u00b7 checked ${ago(c.last_check)}`}</span></div>
    <button class="btn sm ghost" data-act="delco" data-id="${c.id}" aria-label="Remove ${esc(c.name)}">Remove</button></div>`).join('')
  : '<div class="empty">No companies yet.</div>';
function findParts() {
  const el = $('#disc-state'); if (!el || !S.state) return;
  const d = S.state.discovery;
  el.innerHTML = d.note ? `<div class="note ${d.running ? 'accent' : ''}">${d.running ? '<span class="spin"></span>' : ''}<span class="grow">${esc(d.note)}</span></div>` : '';
  const b = $('#discbtn'); if (b) b.disabled = d.running;
  if (!d.running && S._discWas) api('/api/companies').then(cs => { const l = $('#colist'); if (l) l.innerHTML = coList(cs); });
  S._discWas = d.running;
}

/* ================================================================== RESUME */
VIEWS.resume = async (v) => {
  const [info, p, s] = await Promise.all([api('/api/resume'), api('/api/profile'), api('/api/settings')]);
  S.profile = p; S.settings = s;
  const c = p.contact || {};
  const field = ([k, l, hint]) => `<label class="f">${l}${hint ? ` <span class="hint">${hint}</span>` : ''}<input class="in" data-c="${k}" value="${esc(c[k] || '')}"></label>`;
  v.innerHTML = `
  ${head('My resume', 'Add your resume once. Flare makes a copy fitted to each job, using only what\u2019s in your resume.')}
  ${dropZone(info)}
  ${info.has ? `
  <section class="card"><h2>Your contact info</h2><p class="muted">Flare read this from your resume. Fix anything that's wrong.</p>
    <div class="grid g3">${[['first_name', 'First name'], ['last_name', 'Last name'], ['email', 'Email'], ['phone', 'Phone'], ['city', 'City'], ['state', 'State'], ['zip', 'ZIP code']].map(field).join('')}</div>
  </section>
  <details class="more"><summary>Work history <span>(${plural((p.experience || []).length, 'job')} found)</span></summary><div class="body">
    <p class="muted">Each line under "What you did" is one bullet point.</p>
    <div id="roles" class="stack">${(p.experience || []).map(roleEd).join('') || '<div class="empty">No jobs found yet.</div>'}</div>
    <div><button class="btn sm" data-act="addrole">+ Add a job</button></div></div></details>
  <details class="more"><summary>Skills, school and licenses</summary><div class="body">
    <label class="f">Skills <span class="hint">Separate with commas</span><textarea class="in" id="p-skills" rows="3">${esc((p.skills || []).join(', '))}</textarea></label>
    <label class="f">Licenses and certifications <span class="hint">One per line</span><textarea class="in" id="p-certs" rows="3">${esc((p.certifications || []).join('\n'))}</textarea></label>
    <div class="grid g2"><label class="f">Years of work experience<input class="in" id="p-years" inputmode="numeric" value="${esc(p.total_years || 0)}"></label>
      <label class="f">Highest school level<select class="in" id="p-edu">${['', 'High school', 'Some college', "Associate's", "Bachelor's", "Master's", 'Doctorate'].map(o => `<option ${p.highest_education === o ? 'selected' : ''}>${o}</option>`).join('')}</select></label></div>
    <div id="edus" class="stack">${(p.education || []).map(eduEd).join('')}</div>
    <div><button class="btn sm" data-act="addedu">+ Add a school</button></div></div></details>
  <details class="more"><summary>More details <span>(optional)</span></summary><div class="body">
    <div class="grid g2">${[['address', 'Street address'], ['linkedin', 'LinkedIn link'], ['website', 'Website']].map(field).join('')}</div>
    <label class="f">Headline <span class="hint">A few words under your name. Example: Medical Assistant</span><input class="in" id="p-headline" value="${esc(p.headline || '')}"></label>
    <label class="f">Summary<textarea class="in" id="p-summary" rows="4">${esc(p.summary || '')}</textarea></label></div></details>
  <section class="card"><h2>How your resume looks</h2>
    <div class="grid g4">${Object.entries(s.templates).map(([k, l]) => `<button type="button" class="tpl ${s.template === k ? 'on' : ''}" data-act="tpl" data-k="${k}" aria-pressed="${s.template === k}">
      <div class="pv" aria-hidden="true">${TPL_PREV[k]}</div><span><b>${l}</b>${k === 'ats' ? ' <span class="small muted">(best)</span>' : ''}</span></button>`).join('')}</div>
    <div class="row"><button class="btn" data-act="preview" data-sample="0">See my resume in this style</button></div>
  </section>
  <div class="savebar"><button class="btn pri" data-act="saveprofile">Save my resume</button></div>` : ''}`;
  wireDrop();
};
function dropZone(info) {
  return `<div class="drop" id="drop" role="button" tabindex="0" aria-label="Upload your resume">
    <b>${info.has ? 'Your resume is added' : 'Drop your resume here'}</b>
    <p>${info.has ? `File: ${esc(info.file)}. To use a different one, drop it here.` : 'A PDF or Word file. Use your most complete resume.'}</p>
    <span class="btn ${info.has ? '' : 'pri'}" style="pointer-events:none">${info.has ? 'Choose a different file' : 'Choose a file'}</span>
    <input type="file" id="file" accept=".pdf,.docx,.txt" class="hide"></div>`;
}
function wireDrop(after) {
  const d = $('#drop'), f = $('#file'); if (!d) return;
  d.onclick = () => f.click();
  d.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); f.click(); } };
  d.ondragover = e => { e.preventDefault(); d.classList.add('over'); };
  d.ondragleave = () => d.classList.remove('over');
  d.ondrop = e => { e.preventDefault(); d.classList.remove('over'); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0], after); };
  f.onchange = () => f.files[0] && upload(f.files[0], after);
}
async function upload(file, after) {
  const d = $('#drop');
  d.innerHTML = `<span class="spin" style="width:30px;height:30px;color:var(--accent)"></span><b>Reading your resume…</b><p>This takes a few seconds.</p>`;
  try {
    const r = await api('/api/resume', { method: 'POST', body: file, raw: true, headers: { 'X-Filename': encodeURIComponent(file.name) } });
    S.profile = r.profile;
    toast(`Done. Found ${plural((r.profile.experience || []).length, 'job')} and ${plural((r.profile.skills || []).length, 'skill')}.`);
    S.settings = await api('/api/settings'); S.state = await api('/api/state');
    if (after) after(r); else go();
  } catch (e) { toast(e.message, true); if (after) after(null, e); else go(); }
}
const roleEd = (e) => `<div class="role-ed" data-role>
  <div class="grid g3"><label class="f">Job title<input class="in" data-r="title" value="${esc(e.title)}"></label><label class="f">Company<input class="in" data-r="company" value="${esc(e.company)}"></label><label class="f">City<input class="in" data-r="location" value="${esc(e.location)}"></label></div>
  <div class="grid g3"><label class="f">Started<input class="in" data-r="start" value="${esc(e.start)}" placeholder="Example: Jan 2022"></label><label class="f">Ended<input class="in" data-r="end" value="${esc(e.end)}" placeholder="Present"></label></div>
  <label class="f">What you did <span class="hint">One per line</span><textarea class="in" data-r="bullets" rows="${Math.max(3, (e.bullets || []).length + 1)}">${esc((e.bullets || []).map(b => b.text ?? b).join('\n'))}</textarea></label>
  <div><button class="btn sm danger" data-act="delrole">Remove this job</button></div></div>`;
const eduEd = (d) => `<div class="row" data-edu><input class="in" data-e="degree" placeholder="Degree" value="${esc(d.degree)}" style="flex:2;min-width:160px" aria-label="Degree"><input class="in" data-e="school" placeholder="School" value="${esc(d.school)}" style="flex:2;min-width:140px" aria-label="School"><input class="in" data-e="year" placeholder="Year" value="${esc(d.year)}" style="width:100px" aria-label="Year"><button class="btn sm ghost" data-act="deledu">Remove</button></div>`;
function collectProfile() {
  const p = { contact: {} };
  $$('[data-c]').forEach(i => p.contact[i.dataset.c] = i.value.trim());
  p.headline = $('#p-headline').value.trim(); p.summary = $('#p-summary').value.trim();
  p.experience = $$('[data-role]').map(r => {
    const g = k => r.querySelector(`[data-r="${k}"]`).value.trim();
    return { title: g('title'), company: g('company'), location: g('location'), start: g('start'), end: g('end'), bullets: g('bullets').split('\n').map(x => x.replace(/^\s*[•\-*]\s*/, '').trim()).filter(Boolean) };
  }).filter(r => r.title || r.bullets.length);
  p.education = $$('[data-edu]').map(r => ({ degree: r.querySelector('[data-e=degree]').value.trim(), school: r.querySelector('[data-e=school]').value.trim(), year: r.querySelector('[data-e=year]').value.trim() })).filter(d => d.degree || d.school);
  p.skills = csv($('#p-skills').value);
  p.certifications = lines('#p-certs');
  p.total_years = parseInt($('#p-years').value) || 0; p.highest_education = $('#p-edu').value;
  return p;
}

/* ================================================================== QUESTIONS */
VIEWS.questions = async (v) => {
  const [qs, mem, p] = await Promise.all([api('/api/questions'), api('/api/answers'), api('/api/profile')]);
  S.qs = qs;
  if (!qs.length) S.qi = 0; else S.qi = Math.min(S.qi || 0, qs.length - 1);
  const q = qs[S.qi];
  const sel = (id, val, opts) => `<select class="in" id="${id}">${opts.map(o => `<option ${String(val || '').toLowerCase() === o.toLowerCase() ? 'selected' : ''}>${o}</option>`).join('')}</select>`;
  const eeo = p.eeo || {};
  v.innerHTML = `
  ${head('Questions', 'When an application asks something Flare doesn\u2019t know, it asks you here. You only answer each question once.')}
  ${q ? qCard(q, qs.length) : `<section class="card big"><div class="ok-line">${OK} No questions right now.</div><p class="muted">New ones show up here when they come in.</p></section>`}
  <details class="more"><summary>Basic answers <span>(used on almost every application)</span></summary><div class="body">
    <div class="grid g2">
      <label class="f">Are you allowed to work in the US?${sel('a-auth', p.work_authorized, ['Yes', 'No'])}</label>
      <label class="f">Do you need a work visa?${sel('a-spons', p.need_sponsorship, ['No', 'Yes'])}</label>
      <label class="f">Would you move for a job?${sel('a-reloc', p.relocate, ['No', 'Yes'])}</label>
      <label class="f">When could you start? <span class="hint">Example: 2 weeks</span><input class="in" id="a-notice" value="${esc(p.notice || '')}"></label>
      <label class="f">Nearby towns you can drive to <span class="hint">Separate with commas</span><input class="in" id="a-area" value="${esc((p.local_area || []).join(', '))}" placeholder="Example: Tempe, Mesa"></label>
      <label class="f">Security clearance <span class="hint">Leave empty if you don't have one</span><input class="in" id="a-clear" value="${esc(p.clearance || '')}"></label>
    </div>
    <h3>Optional questions about you</h3><p class="muted small">Employers can't use these to decide. Leaving "decline" is always fine.</p>
    <div class="grid g3">
      <label class="f">Gender<input class="in" id="e-gender" value="${esc(eeo.gender || 'decline')}"></label>
      <label class="f">Race / ethnicity<input class="in" id="e-race" value="${esc(eeo.race || 'decline')}"></label>
      <label class="f">Hispanic or Latino<input class="in" id="e-hispanic" value="${esc(eeo.hispanic || 'decline')}"></label>
      <label class="f">Veteran<input class="in" id="e-veteran" value="${esc(eeo.veteran || 'decline')}"></label>
      <label class="f">Disability<input class="in" id="e-disability" value="${esc(eeo.disability || 'decline')}"></label>
    </div>
    <label class="f">A short note for "anything else?" boxes <span class="hint">Optional</span><textarea class="in" id="a-note" rows="3">${esc(p.cover_note || '')}</textarea></label>
    <div><button class="btn pri" data-act="savestd">Save basic answers</button></div></div></details>
  <details class="more"><summary>Answers you already gave <span>(${mem.length})</span></summary><div class="body">
    ${mem.map(m => `<div class="list-row"><div class="t"><span>${esc(m.text)}</span><b style="font-size:16px">${esc(m.value)}</b></div><button class="btn sm ghost" data-act="delmem" data-k="${esc(m.key)}">Forget</button></div>`).join('') || '<p class="muted">None yet.</p>'}</div></details>`;
};
function qCard(q, total) {
  const multi = q.kind === 'checkbox_group';
  let opts = (q.options || []).filter(o => o && !/^(select|choose|please select)/i.test(o));
  if (!opts.length && q.kind === 'checkbox') opts = ['Yes', 'No'];
  const long = opts.some(o => o.length > 24);
  const body = opts.length
    ? `<div class="answers ${long ? 'long' : ''}" role="${multi ? 'group' : 'radiogroup'}">${opts.map((o, i) => `<button type="button" class="opt" data-act="qopt" data-i="${i}" data-multi="${multi ? 1 : 0}" aria-pressed="false">${esc(o)}</button>`).join('')}</div>${multi ? '<p class="small muted">You can pick more than one.</p>' : ''}`
    : `<${q.kind === 'textarea' ? 'textarea' : 'input'} class="in" id="qa-${q.id}" aria-label="Your answer" placeholder="Type your answer"${q.kind === 'textarea' ? ' rows="4"></textarea>' : '>'}`;
  return `<section class="card big" data-qid="${q.id}">
    <span class="muted">Question ${S.qi + 1} of ${total}${q.company ? ` \u00b7 from ${esc(q.company)}` : ''}</span>
    <h2 style="font-size:24px">${esc(q.text.replace(/\*\s*$/, ''))}</h2>
    ${body}
    <div class="row"><button class="btn pri" data-act="qsave" data-q="${q.id}">Save answer</button>
      <button class="btn ghost" data-act="qskip" data-q="${q.id}">Skip this job instead</button>
      ${total > 1 ? '<button class="btn ghost" data-act="qnext" style="margin-left:auto">Show me the next question</button>' : ''}</div>
  </section>`;
}

/* ================================================================== APPLICATIONS */
const TABS = [['all', 'All', ''], ['sent', 'Sent', 'applied,interview'], ['practice', 'Practice', 'practiced'], ['needs', 'Needs you', 'needs_answer,needs_action,review'],
  ['waiting', 'Waiting', 'queued,applying,new'], ['no', 'Not sent', 'skipped,error']];
VIEWS.applications = async (v, arg) => {
  if (arg) S.appsTab = ({ review: 'needs', needs_action: 'needs', needs_answer: 'needs' }[arg]) || arg;
  const tab = TABS.find(t => t[0] === S.appsTab) || TABS[0];
  const rows = await api(`/api/jobs?status=${tab[2]}&q=&limit=300`);
  v.innerHTML = `
  ${head('My applications', 'Every job Flare looked at. Click one to see exactly what it did.')}
  <div class="tabs" role="tablist">${TABS.map(t => `<button role="tab" class="${t[0] === tab[0] ? 'on' : ''}" aria-selected="${t[0] === tab[0]}" data-act="tab" data-k="${t[0]}">${t[1]}</button>`).join('')}</div>
  <section class="card" style="padding-top:8px;padding-bottom:8px">${rows.length ? rows.map(j => `<a class="list-row" href="#/job/${j.id}"><div class="t"><b>${esc(j.title)}</b>
      <span>${esc(j.company)}${j.location ? ' \u00b7 ' + esc(j.location) : ''}</span></div>${pill(j.status)}<span class="small dim nowrap" style="width:90px;text-align:right">${ago(j.applied_at || j.updated_at || j.found_at)}</span></a>`).join('')
    : '<div class="empty">Nothing here yet.</div>'}</section>`;
};

/* ================================================================== ONE JOB */
VIEWS.job = async (v, id) => {
  const j = await api(`/api/jobs/${id}`);
  const acts = [];
  if (j.status === 'review') acts.push(`<button class="btn pri" data-act="jact" data-a="approve" data-id="${j.id}">Looks good, send it</button>`);
  if (j.status === 'practiced') acts.push(`<button class="btn pri" data-act="jact" data-a="retry" data-id="${j.id}">Send this one for real</button>`);
  if (['error', 'needs_action'].includes(j.status)) acts.push(`<button class="btn pri" data-act="jact" data-a="retry" data-id="${j.id}">Try again</button>`);
  if (j.status === 'skipped') acts.push(`<button class="btn" data-act="jact" data-a="apply" data-id="${j.id}">Apply anyway</button>`);
  if (j.status === 'applied') acts.push(`<button class="btn" data-act="jact" data-a="interview" data-id="${j.id}">I got an interview!</button>`);
  if (['queued', 'review', 'needs_answer', 'error', 'needs_action', 'new'].includes(j.status)) acts.push(`<button class="btn ghost" data-act="jact" data-a="skip" data-id="${j.id}">Don't apply to this one</button>`);
  const what = {
    applied: 'Flare sent this application.', interview: 'You got an interview. Nice work!', practiced: 'Flare filled this out but did not send it (practice mode). Check the picture below.',
    queued: 'This job is waiting in line.', new: 'This job is waiting in line.', applying: 'A bot is filling this out right now.',
    needs_answer: 'This application asked something Flare doesn\u2019t know.', review: 'Look at the resume below, then send it.',
    needs_action: 'This needs you. Usually it means clicking a link in your email.', skipped: 'Flare didn\u2019t apply because it didn\u2019t look like a good fit.',
    error: 'Flare couldn\u2019t finish this one.',
  }[j.status] || '';
  v.innerHTML = `
  <div><a href="#/applications">\u2190 Back to my applications</a></div>
  <div class="page-head"><h1>${esc(j.title)}</h1><p>${esc(j.company)}${j.location ? ' \u00b7 ' + esc(j.location) : ''}${j.pay_lo ? ` \u00b7 ${money(j.pay_lo)}\u2013${money(j.pay_hi)} a year` : ''}</p></div>
  <section class="card"><div class="row">${pill(j.status)}<span style="font-size:17px">${what}</span></div>
    ${j.detail && j.detail !== what ? `<p class="muted">${esc(j.detail)}</p>` : ''}
    ${j.status === 'needs_answer' ? '<div><a class="btn pri" href="#/questions">Answer the question</a></div>' : ''}
    ${acts.length ? `<div class="row">${acts.join('')}</div>` : ''}
    ${j.url ? `<div><a href="${esc(j.url)}" target="_blank" rel="noopener">Open the job posting \u2197</a></div>` : ''}
  </section>
  ${j.has_shot || j.has_resume ? `<section class="card"><h2>What Flare filled in</h2>
    ${j.has_resume ? `<div><a class="btn" href="${fileUrl(j.id, 'resume')}" target="_blank" rel="noopener">Open the resume it used</a></div>` : ''}
    ${j.has_shot ? `<p class="muted">The form right before it was sent. Click to make it bigger.</p><img class="shot" src="${fileUrl(j.id, 'shot')}" alt="The filled-out application form" data-act="zoom">` : ''}
  </section>` : ''}
  ${(j.reasons || []).length ? `<details class="more"><summary>Why Flare ${j.status === 'skipped' ? 'skipped' : 'picked'} this job</summary><div class="body"><ul class="plain">${j.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul></div></details>` : ''}
  ${(j.changes || []).length ? `<details class="more"><summary>How your resume was changed for this job</summary><div class="body"><ul class="plain">${j.changes.map(c => `<li>${esc(c)}</li>`).join('')}</ul></div></details>` : ''}
  ${(j.timeline || []).length ? `<details class="more"><summary>Step by step</summary><div class="body">${j.timeline.map(t => `<div class="feed-line"><span class="tm" style="width:130px">${day(t.ts)}</span><span>${esc(t.text)}</span></div>`).join('')}</div></details>` : ''}
  ${j.description ? `<details class="more"><summary>The job posting</summary><div class="body"><div class="desc">${esc(j.description)}</div></div></details>` : ''}`;
};

/* ================================================================== SETTINGS */
VIEWS.settings = async (v) => {
  const [s, sys, accts] = await Promise.all([api('/api/settings'), api('/api/system'), api('/api/accounts')]);
  S.settings = s; S.sys = sys;
  const tog = (k, label, sub) => `<div class="setrow"><div class="l"><b>${label}</b><span>${sub}</span></div>${sw('t-' + k, s[k], `data-act="setbool" data-k="${k}" aria-label="${label}"`)}</div>`;
  const num = (k, label, sub) => `<div class="setrow"><div class="l"><b>${label}</b><span>${sub}</span></div><input class="in" style="width:130px" inputmode="numeric" data-num="${k}" value="${esc(s[k])}" aria-label="${label}"></div>`;
  v.innerHTML = `
  ${head('Settings', 'The normal settings are already good. You only need to change these if you want to.')}
  <section class="card"><h2>Light or dark</h2>
    <div class="choices">${[['light', 'Light', 'White background'], ['dark', 'Dark', 'Easier on the eyes at night'], ['auto', 'Match my computer', `Follows your ${OSN} setting`]].map(([t, l, d]) =>
      `<button class="choice ${themePref === t ? 'on' : ''}" data-act="pickTheme" data-t="${t}" aria-pressed="${themePref === t}"><b>${l}</b><span>${d}</span></button>`).join('')}</div>
  </section>
  <section class="card"><h2>Pop-up alerts</h2>
    ${tog('notify', 'Tell me when Flare needs me', `A ${OSN} pop-up when a question, a resume or an email link is waiting for you. If you’re in Flare, a bar shows at the top instead.`)}
    <div class="row"><button class="btn sm" data-act="popTest">Send me a test pop-up</button><span class="small muted" id="popstate">${!popsSupported() ? '' : Notification.permission === 'granted' ? 'Pop-ups are on for this window.' : Notification.permission === 'denied' ? `This window blocks pop-ups, so Flare uses ${OS_OWN} own pop-ups instead.` : 'Pop-ups aren’t turned on for this window yet.'}</span></div>
  </section>
  <section class="card"><h2>Practice mode</h2>
    ${tog('practice_mode', 'Practice mode', 'On: Flare fills out applications but doesn\u2019t send them. Off: it sends them.')}
  </section>
  <section class="card"><h2>How fast should Flare go?</h2>
    <p class="muted">Each bot is a browser window that fills out one application at a time. More bots means faster, but your computer works harder.</p>
    <div class="choices">${speedChoices(sys).map(([l, n, d]) => `<button class="choice ${s.bots === n ? 'on' : ''}" data-act="preset" data-n="${n}" aria-pressed="${s.bots === n}"><b>${l}</b><span>${plural(n, 'bot')}. ${d}</span></button>`).join('')}</div>
  </section>
  <section class="card"><h2>Daily limit</h2>
    ${num('daily_cap', 'Most applications per day', 'Flare stops for the day after this many. 20 to 40 is plenty.')}
  </section>
  <details class="more"><summary>AI helper <span>(optional, not needed)</span></summary><div class="body">
    <p class="muted">With your own Claude key, Flare reads resumes better, finds companies for you and writes short answers. It costs a few cents per job, paid on your key. Without a key, everything still works.</p>
    <div class="row"><input class="in" type="password" id="aikey" placeholder="${s.ai_key_set ? 'Key saved (' + esc(s.ai_key_hint) + ')' : 'Paste your key here'}" style="flex:1;min-width:220px" autocomplete="off" aria-label="Claude API key">
      <button class="btn pri" data-act="savekey">Save key</button>${s.ai_key_set ? '<button class="btn" data-act="testkey">Test it</button><button class="btn ghost" data-act="delkey">Remove</button>' : ''}</div>
    <a href="https://console.anthropic.com/" target="_blank" rel="noopener">Where do I get a key? \u2197</a></div></details>
  <details class="more"><summary>LinkedIn <span>(optional)</span></summary><div class="body">
    <div class="note amber">LinkedIn doesn't allow automatic applying and may limit accounts that do it. Use a low daily limit if you turn this on.</div>
    ${tog('linkedin_enabled', 'Apply to LinkedIn "Easy Apply" jobs', 'Uses your job titles to search LinkedIn')}
    <div class="row"><button class="btn" data-act="lisignin">Sign in to LinkedIn</button><span class="muted">${S.state?.linkedin?.signed_in ? 'You signed in before.' : 'Not signed in yet.'}</span></div></div></details>
  <details class="more"><summary>Advanced <span>(you can ignore this)</span></summary><div class="body">
    <div class="setrow"><div class="l"><b>Exact number of bots</b><span>This computer can safely run ${plural(sys.safe_max, 'bot')}.</span></div><b id="botn" style="font-size:24px">${s.bots}</b></div>
    <input type="range" min="1" max="${sys.max}" step="1" value="${s.bots}" id="botslider" aria-label="Number of bots"><div id="botwarn"></div>
    ${tog('tailor', 'Fit my resume to each job', 'Puts your most relevant experience first. Never adds anything new.')}
    ${tog('review_resume', 'Let me check each resume before it\u2019s sent', 'Off means fully automatic')}
    ${tog('show_browsers', 'Show the bot windows', 'Job sites trust visible windows more')}
    ${tog('stop_on_check', 'Stop when a site asks "are you human?"', 'Recommended. Flare never tries to get past these.')}
    ${tog('keep_watching', 'Keep watching after a scan', 'Off: each scan stops by itself when it\u2019s done and closes the browsers. On: Flare keeps running and checks for new jobs every hour.')}
    ${tog('ai_free_text', 'Let AI write open-ended answers', 'Only if you added an AI key. Uses only facts from your resume.')}
    ${num('min_score', 'How picky (0 to 100)', 'Higher means fewer jobs that match better')}
    ${num('desired_salary', 'Pay to ask for when none is listed', 'Yearly. When a range is listed, Flare uses the middle of it.')}
    ${num('salary_ceiling', 'Highest pay to ask for', '0 means no limit')}
    ${num('watch_interval_min', 'Check companies every … minutes', '15 or more')}
    <div class="setrow"><div class="l"><b>Wait between jobs (seconds)</b><span>A random wait in this range looks more human</span></div><div class="row" style="flex-wrap:nowrap"><input class="in" style="width:80px" inputmode="numeric" data-num="delay_min" value="${s.delay_min}" aria-label="Shortest wait"><span class="muted">to</span><input class="in" style="width:80px" inputmode="numeric" data-num="delay_max" value="${s.delay_max}" aria-label="Longest wait"></div></div>
    ${accts.length ? `<h3>Accounts Flare made for you</h3><p class="muted small">Some company sites need an account. Flare made these with your email.</p>${accts.map(a => `<div class="list-row"><div class="t"><b style="font-size:16px">${esc(a.host)}</b><span>${esc(a.email)}</span></div><button class="btn sm" data-act="showpw" data-pw="${esc(a.password)}">Show password</button></div>`).join('')}` : ''}
    <h3>Your data</h3><p class="muted small">Everything is saved only on this computer, in: ${esc(sys.data_folder)}</p>
    <div class="row"><button class="btn danger" data-act="reset" data-w="history">Clear my application list only</button></div>
  </div></details>
  <section class="card"><div class="ch"><div><h2>Tutorial</h2><p class="muted">A 2-minute pretend scan with a made-up person. Nothing is sent.</p></div><button class="btn" data-act="tutOpen">Show me how it works</button></div></section>
  <section class="card"><h2>Start over</h2>
    <p class="muted">Erase everything Flare saved and put it back the way it was when you installed it. Use this before giving the computer to someone else, or to set Flare up for a different person.</p>
    <div><button class="btn danger" data-act="factory">Reset Flare</button></div>
  </section>
  <div class="row"><button class="btn" data-act="quit">Close Flare</button><span class="small dim">Version ${esc(document.querySelector('meta[name="jobops-version"]').content)} \u00b7 free</span></div>`;
  botUI(s.bots);
  const sl = $('#botslider');
  sl.oninput = () => botUI(+sl.value);
  sl.onchange = () => { saveSettings({ bots: +sl.value }, 'Saved'); markSpeed(+sl.value); };
  $$('[data-num]').forEach(i => i.onchange = () => saveSettings({ [i.dataset.num]: toNum(i.value) }, 'Saved'));
};
function speedChoices(sys) {
  const r = sys.recommended, out = [];
  if (r > 1) out.push(['Gentle', r - 1, 'Your computer stays fast.']);
  out.push(['Normal (best)', r, 'Good for this computer.']);
  const f = Math.min(sys.safe_max, r + 2);
  if (f > r) out.push(['Faster', f, 'Leave the computer alone while it runs.']);
  return out;
}
const presets = (sys) => speedChoices(sys);
function markSpeed(n) { $$('[data-act="preset"]').forEach(b => { const on = +b.dataset.n === n; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); }); }
function botUI(n) {
  const sys = S.sys; if (!sys || !$('#botn')) return;
  $('#botn').textContent = n;
  const over = n > sys.safe_max, high = n > sys.recommended && !over;
  $('#botwarn').innerHTML = over ? '<div class="note red">That\u2019s more than this computer can handle well. It may get slow.</div>' : high ? '<div class="note amber">More than we\u2019d suggest. Your computer will feel slower while it runs.</div>' : '';
}
async function saveSettings(ch, msg) {
  try { S.settings = await api('/api/settings', { method: 'PUT', body: ch }); if (msg) toast(msg); } catch (e) { toast(e.message, true); }
}

/* ================================================================== FIRST-TIME SETUP */
const WSTEPS = 5;
VIEWS.welcome = async (v) => {
  S.route = 'welcome'; renderNav();
  const [p, s, sys, info] = await Promise.all([api('/api/profile'), api('/api/settings'), api('/api/system'), api('/api/resume')]);
  S.profile = p; S.settings = s; S.sys = sys;
  const k = S.wiz, c = p.contact || {};
  S.wizResume = info.has;
  const prog = k === 0 || k === 6 ? '' : `<div class="prog"><span class="muted">Step ${k} of ${WSTEPS}</span><div class="bar"><i style="width:${k / WSTEPS * 100}%"></i></div></div>`;
  const foot = (next, label = 'Next', dis = '') => `<div class="foot"><button class="btn ghost" data-act="wback">Back</button><button class="btn pri" data-act="${next}" ${dis}>${label}</button></div>`;
  let pane = '';
  if (k === 0) pane = `<section class="card big"><h1 style="font-size:34px">Let's find you a job.</h1>
    <p style="font-size:18px" class="muted">Flare fills out job applications for you. It's free, and everything stays on this computer.</p>
    <div class="stack" style="font-size:18px">${[['1', 'Add your resume'], ['2', 'Say what job you want'], ['3', 'Press Start']].map(([n, t]) => `<div class="row"><span class="step-n">${n}</span>${t}</div>`).join('')}</div>
    <p class="muted">Setup takes about 3 minutes.</p>
    <div><button class="btn pri huge" data-act="wnext">Let's start</button></div></section>`;
  if (k === 1) pane = `<section class="card big"><h2 style="font-size:26px">Add your resume</h2><p class="muted">Use your most complete resume. Flare only uses what's in it and never makes anything up.</p>
    ${dropZone(info)}${info.has ? foot('wnext') : `<p class="muted">Don’t have it handy? Skip this and look around. You’ll need to add it before Flare can apply to jobs.</p><div class="foot"><button class="btn ghost" data-act="wback">Back</button><button class="btn" data-act="wnext">Skip for now</button></div>`}</section>`;
  if (k === 2) pane = `<section class="card big">${info.has ? `<h2 style="font-size:26px">Is this right?</h2><p class="muted">This goes on every application. Fix anything that's wrong.</p>`
    : `<h2 style="font-size:26px">About you</h2><p class="muted">This goes on every application. You can leave the boxes empty: Flare reads them from your resume when you add it.</p>`}
    <div class="grid g2">${[['first_name', 'First name'], ['last_name', 'Last name'], ['email', 'Email'], ['phone', 'Phone'], ['city', 'City'], ['state', 'State'], ['zip', 'ZIP code']].map(([f, l]) => `<label class="f">${l}<input class="in" data-c="${f}" value="${esc(c[f] || '')}"></label>`).join('')}
      <label class="f">Are you allowed to work in the US?<select class="in" id="w-auth">${['Yes', 'No'].map(o => `<option ${p.work_authorized === o ? 'selected' : ''}>${o}</option>`).join('')}</select></label>
      <label class="f">Do you need a work visa?<select class="in" id="w-spons">${['No', 'Yes'].map(o => `<option ${p.need_sponsorship === o ? 'selected' : ''}>${o}</option>`).join('')}</select></label></div>
    ${foot('wdetails')}</section>`;
  if (k === 3) pane = `<section class="card big"><h2 style="font-size:26px">What job do you want?</h2>
    <label class="f">Job titles <span class="hint">One per line. Example: Medical Assistant</span><textarea class="in" id="w-titles" rows="4">${esc((s.titles || []).join('\n'))}</textarea></label>
    <div class="grid g2"><label class="f">City <span class="hint">Example: Phoenix, AZ</span><input class="in" id="w-locs" value="${esc((s.locations || []).join(', '))}"></label>
      <label class="f">Lowest yearly pay you'd take <span class="hint">Optional</span><input class="in" id="w-floor" inputmode="numeric" value="${s.salary_floor || ''}"></label></div>
    <label class="check"><input type="checkbox" id="w-remote" ${s.remote_ok ? 'checked' : ''}>Work-from-home jobs are OK too</label>
    ${foot('wsearch')}</section>`;
  if (k === 4) pane = `<section class="card big"><h2 style="font-size:26px">Please read this</h2>
    <div class="stack">
      <label class="check"><input type="checkbox" class="wc">Some job websites don't like automatic applying and may limit accounts that do it. I use Flare at my own risk.</label>
      <label class="check"><input type="checkbox" class="wc">My information stays on this computer. It only goes to the job sites I apply to.</label>
      <label class="check"><input type="checkbox" class="wc">I'll look over what Flare fills out. It only uses facts from my resume and my answers.</label></div>
    <div class="note accent">Flare starts in <b>practice mode</b>: it fills out applications but doesn't send them until you say so.</div>
    ${foot('wconsent', 'I understand', 'id="wcons" disabled')}</section>`;
  if (k === 5) pane = `<section class="card big"><h2 style="font-size:26px">How fast should it go?</h2><p class="muted">You can change this later. If you're not sure, keep the one that's picked.</p>
    <div class="choices">${speedChoices(sys).map(([l, n, d]) => `<button class="choice ${n === sys.recommended ? 'on' : ''}" data-act="wbots" data-n="${n}" aria-pressed="${n === sys.recommended}"><b>${l}</b><span>${d}</span></button>`).join('')}</div>
    ${foot('wfinish', 'Finish')}</section>`;
  if (k === 6) pane = `<section class="card big"><h1>You're all set.</h1><p class="muted" style="font-size:18px">Want to see how it works first? You'll do a pretend scan with a made-up person. It takes about 2 minutes and nothing is sent.</p>
    <div class="row"><button class="btn pri huge" data-act="tutOpen">Show me how it works</button><button class="btn huge" data-act="wdone">Skip the tutorial</button></div></section>`;
  v.innerHTML = `<div class="wiz">${prog}${pane}</div>`;
  if (k === 1) wireDrop((r) => { if (r) { S.wiz = 2; } VIEWS.welcome(v); });
  if (k === 4) $$('.wc').forEach(cb => cb.onchange = () => { $('#wcons').disabled = !$$('.wc').every(x => x.checked); });
  if (k === 5) S.wizBots = sys.recommended;
};

/* ================================================================== actions */
const ACT = {
  ...TUT_ACT,
  async popsOn(b) { busy(b, true); const r = await askPops(); busy(b, false); toast(r === 'granted' ? 'Pop-ups are on.' : `OK. Flare will use ${OS_OWN} own pop-ups instead.`); homeParts(); },
  async popTest() {
    const r = await askPops();
    if (r === 'granted' && S.settings?.notify !== false) {
      toast('Switch to another app: the test pop-up shows in 5 seconds.');
      setTimeout(() => { try { const n = new Notification('This is a test', { body: 'Flare will pop up like this when it needs you. Click here to come back.', tag: 'jobops-test', requireInteraction: true }); n.onclick = () => { window.focus(); n.close(); }; } catch (e) { } }, 5000);
    } else {
      try { const x = await api('/api/notify/test', { method: 'POST', body: {} }); toast(x.ok ? `Sent a ${OSN} pop-up.` : 'Pop-ups aren\u2019t available on this computer.', !x.ok); } catch (e) { toast(e.message, true); }
    }
  },
  hideAttn(b) { S.attnHidden = b.dataset.sig; S.attnFresh = null; renderAttn(); },
  goAttn(a) { S.attnFresh = null; location.hash = a.getAttribute('href'); },
  flipTheme() { setTheme(isDark() ? 'light' : 'dark'); },
  pickTheme(b) { setTheme(b.dataset.t); },
  async start(b) { busy(b, true); if (S.settings?.notify !== false) await askPops(); try { S.state = await api('/api/engine', { method: 'POST', body: { action: 'start' } }); renderNav(); homeParts(); } catch (e) { toast(e.message, true); busy(b, false); } },
  async pause() { await api('/api/engine', { method: 'POST', body: { action: 'pause' } }); },
  async resume() { await api('/api/engine', { method: 'POST', body: { action: 'resume' } }); },
  async stop() { if (await confirmBox('Stop the scan?', 'The bots finish the page they\u2019re on, then close their browser windows.', 'Stop')) { await api('/api/engine', { method: 'POST', body: { action: 'stop' } }); toast('Stopping…'); } },
  async golive() {
    if (await confirmBox('Start sending applications for real?', 'Before you do this, open <b>My applications</b> and look at a couple of practice runs to make sure the answers look right.', 'Yes, send for real')) {
      await saveSettings({ practice_mode: false }, 'Done. Applications will now be sent.'); S.state = await api('/api/state'); homeParts();
    }
  },
  async gopractice() { await saveSettings({ practice_mode: true }, 'Practice mode is back on. Nothing will be sent.'); S.state = await api('/api/state'); homeParts(); },
  async watchnow() { await api('/api/engine', { method: 'POST', body: { action: 'watch' } }); toast('Checking for new jobs…'); },
  async savesearch(b) {
    busy(b, true);
    await saveSettings({ titles: lines('#d-titles'), locations: csv($('#d-locs').value), remote_ok: $('#d-remote').checked,
      exclude_words: csv($('#d-excl').value), exclude_companies: csv($('#d-exco').value), salary_floor: toNum($('#d-floor').value) }, 'Saved');
    await api('/api/engine', { method: 'POST', body: { action: 'rescore' } });
    busy(b, false);
  },
  async discover() { await ACT.savesearch($('[data-act="savesearch"]')); await api('/api/discover', { method: 'POST', body: {} }); },
  async addsmart(b) {
    const val = $('#c-add').value.trim(); if (!val) return toast('Paste a link or type a company name first', true);
    const isLink = /^https?:\/\/|^www\.|\.[a-z]{2,}\//i.test(val);
    busy(b, true);
    try {
      if (isLink) { const r = await api('/api/companies', { method: 'POST', body: { url: /^https?:/i.test(val) ? val : 'https://' + val } }); toast(r.company ? `Added ${r.company.name}. Checking it for jobs now.` : 'Added that job. Flare will apply to it next.'); }
      else { const r = await api('/api/companies/find', { method: 'POST', body: { name: val } }); toast(`Added ${r.company.name}. Checking it for jobs now.`); }
      go();
    } catch (e) {
      busy(b, false);
      toast(isLink ? e.message : `Couldn\u2019t find "${val}" automatically. Try pasting the link to their Careers page instead.`, true);
    }
  },
  async delco(b) { if (await confirmBox('Remove this company?', 'Flare stops checking it. Applications already sent stay in your list.', 'Remove', true)) { await api(`/api/companies/${b.dataset.id}`, { method: 'DELETE' }); go(); } },
  async tpl(b) { await saveSettings({ template: b.dataset.k }); $$('.tpl[data-k]').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); }); },
  async preview(b) {
    const url = `/api/resume/preview?template=${S.settings.template}&sample=${b.dataset.sample}&t=${encodeURIComponent(TOKEN)}`;
    const m = modal(`<div class="ch" style="display:flex;justify-content:space-between;align-items:center"><h2>Your resume in the ${esc(S.settings.templates[S.settings.template])} style</h2><button class="btn sm" data-close>Close</button></div>
      <div id="pvwrap" class="empty"><span class="spin"></span> One moment…</div>`, { wide: true });
    try {
      const r = await fetch(url); if (!r.ok) throw new Error((await r.json()).error);
      const blob = URL.createObjectURL(await r.blob());
      m.el.querySelector('#pvwrap').outerHTML = `<iframe class="pdf" src="${blob}" title="Resume preview"></iframe>`;
    } catch (e) { m.el.querySelector('#pvwrap').textContent = e.message; }
  },
  async setbool(el) { await saveSettings({ [el.dataset.k]: el.checked }, 'Saved'); S.state = await api('/api/state'); if (el.dataset.k === 'notify') { if (el.checked) await askPops(); connect(); } },
  addrole() { const r = $('#roles'); if (r.querySelector('.empty')) r.innerHTML = ''; r.insertAdjacentHTML('beforeend', roleEd({})); r.lastElementChild.querySelector('input').focus(); },
  delrole(b) { b.closest('[data-role]').remove(); },
  addedu() { $('#edus').insertAdjacentHTML('beforeend', eduEd({})); },
  deledu(b) { b.closest('[data-edu]').remove(); },
  async saveprofile(b) { busy(b, true); try { S.profile = await api('/api/profile', { method: 'PUT', body: collectProfile() }); toast('Saved'); } catch (e) { toast(e.message, true); } busy(b, false); },
  qopt(b) {
    const card = b.closest('[data-qid]');
    if (b.dataset.multi === '1') { b.classList.toggle('on'); b.setAttribute('aria-pressed', b.classList.contains('on')); return; }
    card.querySelectorAll('.opt').forEach(o => { o.classList.toggle('on', o === b); o.setAttribute('aria-pressed', o === b); });
  },
  async qsave(b) {
    const card = b.closest('[data-qid]'), id = b.dataset.q;
    const q = S.qs.find(x => String(x.id) === id);
    const on = [...card.querySelectorAll('.opt.on')].map(o => o.textContent.trim());
    const inp = card.querySelector('#qa-' + id);
    const value = inp ? inp.value.trim() : (q.kind === 'checkbox_group' ? on : on[0]);
    if (!value || (Array.isArray(value) && !value.length)) return toast('Pick or type an answer first', true);
    busy(b, true);
    try { await api(`/api/questions/${id}`, { method: 'POST', body: { value } }); toast(S.state?.running ? 'Saved. Flare is finishing that application now.' : 'Saved. Flare finishes that application on your next scan.'); go(); } catch (e) { toast(e.message, true); busy(b, false); }
  },
  async qskip(b) { await api(`/api/questions/${b.dataset.q}`, { method: 'POST', body: { skip: true } }); toast('OK, Flare won\u2019t apply to the jobs that asked this.'); go(); },
  qnext() { S.qi = ((S.qi || 0) + 1) % Math.max(1, S.qs.length); VIEWS.questions($('#view')); },
  async savestd(b) {
    busy(b, true);
    const g = id => $(id).value.trim();
    await api('/api/profile', { method: 'PUT', body: { work_authorized: g('#a-auth'), need_sponsorship: g('#a-spons'), relocate: g('#a-reloc'), notice: g('#a-notice'), clearance: g('#a-clear'),
      local_area: csv(g('#a-area')), cover_note: g('#a-note'),
      eeo: { gender: g('#e-gender'), race: g('#e-race'), hispanic: g('#e-hispanic'), veteran: g('#e-veteran'), disability: g('#e-disability') } } });
    busy(b, false); toast('Saved');
  },
  async delmem(b) { await api('/api/answers', { method: 'DELETE', body: { key: b.dataset.k } }); go(); },
  tab(b) { S.appsTab = b.dataset.k; VIEWS.applications($('#view')); },
  async jact(b) { busy(b, true); try { await api(`/api/jobs/${b.dataset.id}/action`, { method: 'POST', body: { action: b.dataset.a } }); toast('Done'); go(); } catch (e) { toast(e.message, true); busy(b, false); } },
  zoom(img) { modal(`<img src="${img.src}" alt="The filled-out application form" style="width:100%;border-radius:10px"><div class="row" style="justify-content:flex-end"><button class="btn" data-close>Close</button></div>`, { wide: true }); },
  preset(b) { const n = +b.dataset.n; markSpeed(n); const sl = $('#botslider'); if (sl) sl.value = n; botUI(n); saveSettings({ bots: n }, 'Saved'); },
  async savekey(b) { const k = $('#aikey').value.trim(); if (!k) return toast('Paste your key first', true); busy(b, true); await saveSettings({ ai_key: k }); const r = await api('/api/ai/test', { method: 'POST', body: {} }); toast(r.ok ? 'Your key works.' : 'Saved, but the key didn\u2019t work: ' + (r.error || ''), !r.ok); S.state = await api('/api/state'); go(); },
  async testkey(b) { busy(b, true); const r = await api('/api/ai/test', { method: 'POST', body: {} }); busy(b, false); toast(r.ok ? 'Your key works.' : 'It didn\u2019t work: ' + (r.error || ''), !r.ok); },
  async delkey() { if (await confirmBox('Remove your AI key?', 'Everything else keeps working.', 'Remove', true)) { await saveSettings({ ai_key: '' }, 'Removed'); S.state = await api('/api/state'); go(); } },
  async liShow() { await api('/api/linkedin/wait', { method: 'POST', body: { do: 'show' } }); toast('Look for the Chrome window with LinkedIn in it.'); },
  async liSkip(b) { busy(b, true); await api('/api/linkedin/wait', { method: 'POST', body: { do: 'skip' } }); },
  async lisignin() { try { await api('/api/linkedin/signin', { method: 'POST', body: {} }); toast('A window is opening. Sign in to LinkedIn there. It closes by itself when you\u2019re done.'); } catch (e) { toast(e.message, true); } },
  showpw(b) { modal(`<h2>Password</h2><p style="font-size:18px;user-select:all;overflow-wrap:anywhere;font-family:Consolas,monospace">${esc(b.dataset.pw)}</p><div class="row" style="justify-content:flex-end"><button class="btn" data-close>Close</button></div>`); },
  async reset(b) {
    const all = b.dataset.w === 'everything';
    if (await confirmBox(all ? 'Erase everything?' : 'Clear your application list?', all ? 'This deletes your resume, answers, companies and settings from this computer. You can\u2019t undo this.' : 'This deletes the list of jobs and the saved resumes and pictures. Your resume, answers and companies stay.', all ? 'Erase everything' : 'Clear it', true)) {
      try { await api('/api/reset', { method: 'POST', body: { what: b.dataset.w } }); toast('Done'); S.settings = null; if (all) { S.wiz = 0; location.hash = '#/welcome'; } go(); } catch (e) { toast(e.message, true); }
    }
  },
  factory() {
    const m = modal(`<h2>Reset Flare?</h2>
      <p>This stops the bots and permanently erases:</p>
      <ul class="plain"><li>Your resume and every resume Flare made for a job</li><li>All your applications, answers and questions</li>
        <li>Your companies, job search and all settings</li><li>Saved job-site logins, LinkedIn sign-in, pictures of forms, and the bot logs</li></ul>
      <p class="muted">You can't undo this. Flare will start fresh with the setup steps.</p>
      <label class="f"><span>Type <b>RESET</b> to confirm</span><input class="in" id="resetword" autocomplete="off" aria-label="Type RESET to confirm"></label>
      <div class="row" style="justify-content:flex-end"><button class="btn ghost" data-close>Cancel</button><button class="btn danger" id="resetgo" disabled>Erase everything</button></div>`);
    const inp = m.el.querySelector('#resetword'), btn = m.el.querySelector('#resetgo');
    inp.focus();
    inp.oninput = () => { btn.disabled = inp.value.trim().toUpperCase() !== 'RESET'; };
    btn.onclick = async () => {
      busy(btn, true, 'Erasing…');
      try {
        await api('/api/reset', { method: 'POST', body: { what: 'factory' } });
        m.close();
        try { localStorage.removeItem('jobops-theme'); } catch (e) { }
        themePref = 'auto'; applyTheme();
        Object.assign(S, { settings: null, profile: null, qs: [], feed: [], wiz: 0, attnFresh: null, attnHidden: '' });
        toast('Flare was reset. Everything was erased.');
        await loadBasics();
        if (location.hash === '#/welcome') go(); else location.hash = '#/welcome';
      } catch (e) { busy(btn, false); toast(e.message, true); }
    };
  },
  async quit() { if (await confirmBox('Close Flare?', 'The bots stop. Open Flare from your desktop to come back.', 'Close')) { await api('/api/quit', { method: 'POST', body: {} }); document.body.innerHTML = '<div class="empty" style="height:100vh;display:flex;flex-direction:column;justify-content:center"><h2>Flare is closed.</h2><p>You can close this window.</p></div>'; } },
  /* setup */
  wnext() { S.wiz++; VIEWS.welcome($('#view')); },
  wback() { S.wiz = Math.max(0, S.wiz - 1); VIEWS.welcome($('#view')); },
  async wdetails(b) {
    busy(b, true);
    const contact = {}; $$('[data-c]').forEach(i => contact[i.dataset.c] = i.value.trim());
    if (S.wizResume && (!contact.email || !contact.first_name)) { busy(b, false); return toast('Please fill in your first name and email', true); }
    await api('/api/profile', { method: 'PUT', body: { contact, work_authorized: $('#w-auth').value, need_sponsorship: $('#w-spons').value } });
    S.wiz = 3; VIEWS.welcome($('#view'));
  },
  async wsearch(b) {
    if (!lines('#w-titles').length) return toast('Type at least one job title', true);
    busy(b, true);
    await saveSettings({ titles: lines('#w-titles'), locations: csv($('#w-locs').value), remote_ok: $('#w-remote').checked, salary_floor: toNum($('#w-floor').value) });
    S.wiz = 4; VIEWS.welcome($('#view'));
  },
  async wconsent() { await saveSettings({ consent: true }); S.wiz = 5; VIEWS.welcome($('#view')); },
  wbots(b) { S.wizBots = +b.dataset.n; $$('[data-act="wbots"]').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); }); },
  async wfinish(b) {
    busy(b, true);
    await askPops();
    await saveSettings({ bots: S.wizBots || 2, setup_done: true, practice_mode: true });
    S.state = await api('/api/state');
    S.wiz = 6; VIEWS.welcome($('#view'));
  },
  async wdone() {
    await saveSettings({ tutorial_seen: true });
    toast(S.wizResume ? 'Last step: pick which companies to apply to.' : 'Add your resume whenever you’re ready.');
    location.hash = S.wizResume ? '#/where' : '#/home';
  },
};
document.addEventListener('click', e => {
  const el = e.target.closest('[data-act]');
  if (el && ACT[el.dataset.act] && !(el.type === 'checkbox')) { e.preventDefault(); ACT[el.dataset.act](el, e); }
});
document.addEventListener('change', e => { const el = e.target.closest('input[type=checkbox][data-act]'); if (el && ACT[el.dataset.act]) ACT[el.dataset.act](el, e); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('#modal-root').innerHTML) $('#modal-root').innerHTML = ''; });

// closing the window: hand pop-up duty back to Flare right away
window.addEventListener('pagehide', () => { if (S.sid && navigator.sendBeacon) navigator.sendBeacon(`/api/bye?sid=${S.sid}&t=${encodeURIComponent(TOKEN)}`); });

(async () => { await loadBasics(); connect(); go(); })();
