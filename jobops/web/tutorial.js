/* The optional hands-on tutorial: a pretend scan with a made-up person. It runs only in this window.
   Nothing here talks to the bots, the database or any job site. (Loaded before app.js, which registers it.) */
'use strict';
const TUT_JOBS = {
  office: { title: 'Office Assistant', co: 'Sunny Valley Clinic', skip: 'Registered Nurse', why: 'it needs a nursing license Jordan doesn\u2019t have' },
  warehouse: { title: 'Warehouse Worker', co: 'Copper Mesa Supply', skip: 'Truck Driver', why: 'it needs a commercial license Jordan doesn\u2019t have' },
  service: { title: 'Customer Service Rep', co: 'Red Rock Credit Union', skip: 'Branch Manager', why: 'it asks for 10 years of experience and Jordan has 3' },
};
const TUT_PARTS = 5;
const TUT_PART = { job: 1, company: 2, start: 3, scan: 3, question: 4, finish: 4, complete: 5, check: 5 };
const TUT = { step: 'intro', job: 'office', answer: '', filled: 0, run: 0 };
const tutFields = () => [
  ['First name', 'Jordan', 'resume'], ['Last name', 'Sample', 'resume'], ['Email', 'jordan.sample@example.com', 'resume'],
  ['Resume', `Jordan_${TUT_JOBS[TUT.job].title.replace(/ /g, '_')}.pdf`, 'made for this job'], ['Are you allowed to work in the US?', 'Yes', 'setup'],
  ['Can you work weekends?', TUT.answer, 'your answer'],
];
const TUT_WAIT = 5;            // the first five fields fill by themselves; the sixth is the question for the person

function tutCoach(text) { return `<div class="coach" aria-live="polite"><span class="coach-tag">Try it</span><span>${text}</span></div>`; }
function tutForm(typing) {
  const j = TUT_JOBS[TUT.job];
  return `<div class="fakewin" aria-label="Pretend application form"><div class="fakebar"><i></i><i></i><i></i><span>Pretend website \u00b7 ${j.co}</span></div>
    <div class="fakebody"><b>${j.title}</b>${tutFields().map(([l, val, src], i) => {
      const done = i < TUT.filled, now = i === TUT.filled && typing;
      const ask = i === TUT_WAIT && TUT.filled === TUT_WAIT && !typing && TUT.step !== 'check';
      return `<div class="ff ${done ? 'done' : ''} ${ask ? 'ask' : ''}"><span>${l}</span><div class="fi" ${now ? 'id="tutnow"' : ''}>${done ? esc(val) : ask ? 'Flare doesn\u2019t know this one' : ''}</div>${TUT.step === 'check' ? `<em>From: ${src}</em>` : ''}</div>`;
    }).join('')}</div></div>`;
}
async function tutType(upTo, then) {      // fill the pretend form like a bot would, one field at a time
  const run = TUT.run;
  const alive = () => run === TUT.run && S.route === 'tutorial';
  const nap = ms => new Promise(r => setTimeout(r, ms));
  const still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  await nap(500);
  while (TUT.filled < upTo) {
    if (!alive()) return;
    $('#tutform').innerHTML = tutForm(true);
    const el = $('#tutnow'), val = tutFields()[TUT.filled][1];
    if (still) await nap(350);
    else for (let i = 1; i <= val.length; i += 2) { if (!alive()) return; el.textContent = val.slice(0, i + 1); await nap(26); }
    await nap(180);
    if (!alive()) return;
    TUT.filled++;
  }
  $('#tutform').innerHTML = tutForm(false);
  await nap(700);
  if (alive()) then();
}
function tutTo(step) { TUT.step = step; TUT.run++; tutorialView($('#view')); window.scrollTo(0, 0); }

function tutorialView(v) {
  S.route = 'tutorial'; renderNav(); renderAttn();
  const t = TUT, j = TUT_JOBS[t.job], part = TUT_PART[t.step];
  const st = S.state || {};
  let h = '';
  if (t.step === 'intro') h = `<section class="card big"><h1>Let's do a pretend scan.</h1>
    <p class="muted" style="font-size:18px">You press the buttons and see what Flare does. It takes about 2 minutes.</p>
    <div class="note accent">This uses a made-up person named Jordan and a made-up company. Nothing is sent, and nothing changes in your Flare.</div>
    <div class="row"><button class="btn pri huge" data-act="tutGo" data-s="job">Start the tutorial</button><button class="btn ghost" data-act="tutExit">Not now</button></div></section>`;
  if (t.step === 'job') h = `<section class="card big"><h2>What job does Jordan want?</h2>${tutCoach('Pick any one. In the real Flare, you type your own job titles.')}
    <div class="choices">${Object.entries(TUT_JOBS).map(([k, x]) => `<button class="choice" data-act="tutJob" data-k="${k}"><b>${x.title}</b><span>Phoenix, AZ</span></button>`).join('')}</div></section>`;
  if (t.step === 'company') h = `<section class="card big"><h2>Which company should Flare check?</h2>${tutCoach('We typed one in for you. Press <b>Add</b>.')}
    <div class="row"><input class="in" value="${j.co}" readonly style="flex:1;min-width:220px" aria-label="Company name"><button class="btn pri glow" data-act="tutGo" data-s="start">Add</button></div>
    <p class="small muted">In the real Flare, you type a company's name or paste the link to its jobs page.</p></section>`;
  if (t.step === 'start') h = `<section class="card big"><h1>Flare is ready.</h1><p>It will check <b>${j.co}</b> for <b>${j.title}</b> jobs.</p>${tutCoach('This is the only button you need. Press <b>Start scan</b>.')}
    <div class="row"><button class="btn pri huge glow" data-act="tutGo" data-s="scan">Start scan</button></div></section>`;
  if (t.step === 'scan' || t.step === 'finish') h = `<section class="card big"><h1>${t.step === 'scan' ? 'Flare is scanning.' : 'Flare is finishing the form.'}</h1>
    <div class="stack" id="tutlog">${t.step === 'scan' ? `<div class="ok-line">${OK} Found 2 jobs at ${j.co}</div>
      <p class="muted">Skipped <b>${j.skip}</b> because ${j.why}.</p>` : `<div class="ok-line">${OK} Got your answer. Flare remembers it for next time.</div>`}
      <div class="ok-line"><span class="spin"></span><span>Filling out <b>${j.title}</b></span></div></div>
    ${tutCoach(t.step === 'scan' ? 'Just watch. The real bots do this in their own browser window. You can keep using your computer.' : 'Almost done. Watch the last box.')}
    <div id="tutform">${tutForm(false).replace('ff  ask', 'ff')}</div></section>`;
  if (t.step === 'question') h = `<section class="card big"><div class="note amber"><span class="grow"><b>Flare needs you.</b> ${j.co} asked something Jordan's resume doesn't say.</span></div>
    <h2>Can you work weekends?</h2>${tutCoach('Flare never guesses. Pick an answer for Jordan.')}
    <div class="answers row">${['Yes', 'No'].map(a => `<button class="btn huge" data-act="tutAnswer" data-a="${a}">${a}</button>`).join('')}</div>
    <p class="small muted">You only answer each question once. In the real Flare, questions wait on the <b>Questions</b> page while the bots keep working on other jobs.</p></section>`;
  if (t.step === 'complete') h = `<section class="card big"><h1>Scan complete.</h1><p>The bots stopped and closed their windows by themselves.</p>
    <div class="grid g4">${[[2, 'jobs found'], [1, 'practice run'], [1, 'question answered'], [1, 'not a good fit']].map(([n, l]) => `<div class="num-card"><b>${n}</b><span>${l}</span></div>`).join('')}</div>
    ${tutCoach('Always check its work at first. Press the button to see the form.')}
    <div class="row"><button class="btn pri huge glow" data-act="tutGo" data-s="check">See what it filled out</button></div></section>`;
  if (t.step === 'check') h = `<section class="card big"><h2>Here's what Flare filled out</h2><p class="muted">Under each box you can see where the answer came from.</p>
    ${tutForm(false)}
    <div class="note accent"><span><b>It was not sent.</b> Flare starts in practice mode: it fills out the form but never presses Submit. When you trust it, press <b>Start sending for real</b> on Home.</span></div>
    <div class="row"><button class="btn pri huge" data-act="tutGo" data-s="done">Looks good</button></div></section>`;
  if (t.step === 'done') {
    const next = !st.has_resume ? ['Add my resume', '#/resume', 'Now it\u2019s your turn. First, Flare needs your resume.']
      : !st.companies && !st.linkedin?.enabled ? ['Choose where to apply', '#/where', 'Now it\u2019s your turn. Pick the companies you want.']
        : ['Go to Home', '#/home', 'Now it\u2019s your turn. Press Start scan on Home.'];
    h = `<section class="card big"><h1>That's all there is to it.</h1><p style="font-size:18px">${next[2]}</p>
      <div class="stack">${['Pick a job and some companies', 'Press Start scan', 'Answer a question if Flare asks', 'Check what it filled out'].map((x, i) => `<div class="row"><span class="step-n">${i + 1}</span>${x}</div>`).join('')}</div>
      <div class="row"><button class="btn pri huge" data-act="tutExit" data-to="${next[1]}">${next[0]}</button><button class="btn ghost" data-act="tutAgain">Do it again</button></div></section>`;
  }
  const prog = part ? `<div class="prog"><div class="row" style="justify-content:space-between"><span class="muted">Tutorial \u00b7 part ${part} of ${TUT_PARTS}</span><button class="link" data-act="tutExit">Leave tutorial</button></div><div class="bar"><i style="width:${part / TUT_PARTS * 100}%"></i></div></div>` : '';
  v.innerHTML = `<div class="wiz">${prog}${h}</div>`;
  if (t.step === 'scan') tutType(TUT_WAIT, () => tutTo('question'));
  if (t.step === 'finish') tutType(TUT_WAIT + 1, () => tutTo('complete'));
}
const TUT_ACT = {
  tutOpen() { Object.assign(TUT, { step: 'intro', filled: 0, answer: '' }); TUT.run++; if (location.hash === '#/tutorial') go(); else location.hash = '#/tutorial'; },
  tutGo(b) { if (b.dataset.s === 'scan') { TUT.filled = 0; TUT.answer = ''; } tutTo(b.dataset.s); },
  tutJob(b) { TUT.job = b.dataset.k; tutTo('company'); },
  tutAnswer(b) { TUT.answer = b.dataset.a; tutTo('finish'); },
  tutAgain() { Object.assign(TUT, { filled: 0, answer: '' }); tutTo('job'); },
  async tutExit(b) { TUT.run++; TUT.step = 'intro'; await saveSettings({ tutorial_seen: true }); location.hash = b.dataset.to || '#/home'; },
  async tutHide() { await saveSettings({ tutorial_seen: true }); homeParts(); },
};
