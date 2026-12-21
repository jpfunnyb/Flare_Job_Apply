"""Fake job sites that behave like Greenhouse, Lever and Workday, for end-to-end tests.
Run: python tests/mock_sites.py  (serves http://127.0.0.1:9100)"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SUBMISSIONS = []
ACCOUNTS = {}

OPS_DESC = ("<p>We need an Operations Manager to lead warehouse and dispatch staff, manage vendor contracts and budgets, "
            "build schedules in Excel and run safety audits. 3+ years of experience required. Pay: $78,000 - $96,000 per year.</p>")
RN_DESC = "<p>Registered Nurse. Active Arizona RN license required. Provide patient care on a med-surg unit.</p>"
SWE_DESC = "<p>Software Engineer. Build distributed systems in Go and Kubernetes. 5+ years of experience.</p>"

GH_JOBS = {"jobs": [
    {"id": 101, "title": "Operations Manager", "location": {"name": "Phoenix, AZ"}, "absolute_url": "http://127.0.0.1:9100/gh/acme/101", "content": OPS_DESC.replace("<", "&lt;").replace(">", "&gt;")},
    {"id": 102, "title": "Registered Nurse - Clinic Operations", "location": {"name": "Phoenix, AZ"}, "absolute_url": "http://127.0.0.1:9100/gh/acme/102", "content": RN_DESC.replace("<", "&lt;").replace(">", "&gt;")},
    {"id": 103, "title": "Senior Software Engineer", "location": {"name": "Remote"}, "absolute_url": "http://127.0.0.1:9100/gh/acme/103", "content": SWE_DESC},
]}

GH_FORM = """<!doctype html><html><head><title>Apply</title><style>
.select__menu{border:1px solid #ccc} .hidden{display:none}</style></head><body>
<h1>Operations Manager</h1>
<form id="application-form" onsubmit="event.preventDefault(); send();">
 <label for="first_name">First Name *</label><input id="first_name" name="first_name" required>
 <label for="last_name">Last Name *</label><input id="last_name" name="last_name" required>
 <label for="email">Email *</label><input id="email" type="email" required>
 <label for="phone">Phone</label><input id="phone">
 <label for="candidate-location">Location (City) *</label>
 <input id="candidate-location" role="combobox" aria-autocomplete="list" required oninput="sug(this)">
 <div id="loc-list" role="listbox"></div>
 <div><label for="resume">Resume/CV *</label><button type="button" onclick="document.getElementById('resume').click()">Attach</button>
  <input type="file" id="resume" class="hidden" required></div>
 <label for="q_auth">Are you legally authorized to work in the United States? *</label>
 <select id="q_auth" required><option value="">Select...</option><option>Yes</option><option>No</option></select>
 <label for="q_spons">Will you now or in the future require sponsorship? *</label>
 <select id="q_spons" required><option value="">Select...</option><option>Yes</option><option>No</option></select>
 <label for="q_salary">What are your salary expectations? *</label><input id="q_salary" required>
 <fieldset><legend>Do you have a valid forklift certification? *</legend>
  <label><input type="radio" name="forklift" value="yes" required>Yes</label><label><input type="radio" name="forklift" value="no">No</label></fieldset>
 <label for="gender">Gender</label><select id="gender"><option value="">Select...</option><option>Male</option><option>Female</option><option>Decline To Self Identify</option></select>
 <label><input type="checkbox" id="consent" required> I certify that the information provided is true and complete *</label>
 <button type="submit">Submit application</button>
</form>
<script>
function sug(el){ const l=document.getElementById('loc-list'); l.innerHTML='';
  if(el.value.length>2){ ['Phoenix, Arizona, United States','Phoenix City, Alabama'].forEach(t=>{const o=document.createElement('div');o.setAttribute('role','option');o.textContent=t;o.onclick=()=>{el.value=t;l.innerHTML='';};l.append(o);}); } }
function send(){
  const g=id=>document.getElementById(id);
  const data={site:'greenhouse', first:g('first_name').value,last:g('last_name').value,email:g('email').value,phone:g('phone').value,
    location:g('candidate-location').value, file:g('resume').files.length? g('resume').files[0].name:'', auth:g('q_auth').value, spons:g('q_spons').value,
    salary:g('q_salary').value, forklift:(document.querySelector('input[name=forklift]:checked')||{}).value, gender:g('gender').value, consent:g('consent').checked};
  fetch('/submit',{method:'POST',body:JSON.stringify(data)}).then(()=>{document.body.innerHTML='<h1>Thank you for applying!</h1><p>Your application has been received.</p>';});
}
</script></body></html>"""

LEVER_POSTINGS = [{
    "id": "a1b2c3", "text": "Logistics Coordinator", "categories": {"location": "Phoenix, AZ", "team": "Ops"},
    "hostedUrl": "http://127.0.0.1:9100/lever/northwind/a1b2c3", "applyUrl": "http://127.0.0.1:9100/lever/northwind/a1b2c3/apply",
    "descriptionPlain": "Coordinate dispatch staff schedules, vendor relations and shipping. Excel skills. 2+ years of experience.",
    "lists": [{"text": "What you'll do", "content": "<li>Build weekly schedules</li><li>Manage vendors</li>"}],
    "additionalPlain": "", "salaryRange": {"min": 60000, "max": 72000, "interval": "per-year-salary"}}]

LEVER_FORM = """<!doctype html><html><body><h2>Logistics Coordinator</h2>
<form id="application-form" onsubmit="event.preventDefault(); send();">
 <div class="application-question"><label>Resume/CV<input type="file" name="resume" id="resume-upload-input" required></label></div>
 <div class="application-question"><label>Full name<input name="name" required></label></div>
 <div class="application-question"><label>Email<input name="email" type="email" required></label></div>
 <div class="application-question"><label>Phone<input name="phone"></label></div>
 <div class="application-question"><label>Current company<input name="org"></label></div>
 <div class="application-question"><label>LinkedIn URL<input name="urls[LinkedIn]"></label></div>
 <div class="application-question"><label>How many years of experience do you have in logistics?<select name="cards[0]" required>
   <option value="">Select...</option><option>0-1 years</option><option>2-4 years</option><option>5+ years</option></select></label></div>
 <div class="application-question"><label>Additional information<textarea name="comments"></textarea></label></div>
 <button type="submit" id="btn-submit">Submit application</button></form>
<script>function send(){ const f=document.getElementById('application-form'); const d={site:'lever'};
 for(const el of f.elements){ if(!el.name) continue; d[el.name]= el.type==='file' ? (el.files[0]||{}).name : el.value; }
 fetch('/submit',{method:'POST',body:JSON.stringify(d)}).then(()=>{document.body.innerHTML='<h2>Application submitted!</h2>';}); }</script></body></html>"""

WD_JOB = {"title": "Supply Chain Analyst", "externalPath": "/job/Phoenix-AZ/Supply-Chain-Analyst_R-555", "locationsText": "Phoenix, AZ"}
WD_DETAIL = {"jobPostingInfo": {"title": "Supply Chain Analyst", "jobReqId": "R-555", "location": "Phoenix, AZ",
                                "externalUrl": "http://127.0.0.1:9100/wdjob/R-555",
                                "jobDescription": "<p>Analyze shipping data in Excel, manage vendor relations and schedules. Budgeting experience preferred.</p>"}}

WD_PAGE = """<!doctype html><html><body><div id="app"></div>
<script>
const app=document.getElementById('app'); const S={step:'job', data:{site:'workday'}};
function btn(aid,text,fn){const b=document.createElement('button');b.setAttribute('data-automation-id',aid);b.textContent=text;b.onclick=fn;return b;}
function field(aid,label,type){const d=document.createElement('div');d.setAttribute('data-automation-id','formField-'+aid);
  d.innerHTML=`<label for="${aid}" data-automation-id="formLabel">${label}</label><input id="${aid}" data-automation-id="${aid}" type="${type||'text'}">`;return d;}
function popup(id,label,opts){const d=document.createElement('div');d.setAttribute('data-automation-id','formField-'+id);
  d.innerHTML=`<label id="lbl-${id}">${label}</label><button type="button" aria-haspopup="listbox" aria-labelledby="lbl-${id} val-${id}" id="${id}"><span id="val-${id}">Select One</span></button>`;
  const b=d.querySelector('button'); b.onclick=()=>{ const ul=document.createElement('ul'); ul.setAttribute('role','listbox');
    opts.forEach(o=>{const li=document.createElement('li');li.setAttribute('role','option');li.setAttribute('data-automation-id','promptOption');li.textContent=o;
      li.onclick=()=>{d.querySelector('#val-'+id).textContent=o; S.data[id]=o; ul.remove();}; ul.append(li);});
    document.body.append(ul); }; return d;}
function render(){ app.innerHTML='';
 if(S.step==='job'){ app.innerHTML='<h1>Supply Chain Analyst</h1>'; app.append(btn('adventureButton','Apply',()=>{S.step='choose';render();})); }
 else if(S.step==='choose'){ app.append(btn('applyManually','Apply Manually',()=>{S.step='create';render();})); }
 else if(S.step==='create'){ app.innerHTML='<h2>Create Account</h2>'; app.append(field('email','Email Address *'),field('password','Password *','password'),field('verifyPassword','Verify New Password *','password'));
   const cb=document.createElement('input');cb.type='checkbox';cb.setAttribute('data-automation-id','createAccountCheckbox');app.append(cb);
   app.append(btn('createAccountSubmitButton','Create Account',()=>{ const e=document.getElementById('email').value,p=document.getElementById('password').value;
     if(e && p && p===document.getElementById('verifyPassword').value){ S.data.account=e; fetch('/wd-account',{method:'POST',body:JSON.stringify({e,p})}); S.step='info'; render(); } })); }
 else { const page=document.createElement('div'); page.setAttribute('data-automation-id','applyFlowPage'); app.append(page);
   if(S.step==='info'){ page.innerHTML='<h2>My Information</h2>'; page.append(popup('source','How Did You Hear About Us? *',['Job Board','Company Website','Referral']),
       field('legalNameSection_firstName','First Name *'), field('legalNameSection_lastName','Last Name *'), field('addressSection_city','City *'),
       popup('state','State *',['Alabama','Arizona','California']), field('phone-number','Phone Number *'));
     page.append(btn('bottom-navigation-next-button','Save and Continue',()=>{ const g=i=>document.getElementById(i).value;
       if(!S.data.source||!S.data.state||!g('legalNameSection_firstName')||!g('phone-number')) return;
       Object.assign(S.data,{first:g('legalNameSection_firstName'),last:g('legalNameSection_lastName'),city:g('addressSection_city'),phone:g('phone-number')}); S.step='exp'; render(); })); }
   else if(S.step==='exp'){ page.innerHTML='<h2>My Experience</h2><label for="res">Resume/CV *</label><input type="file" id="res" data-automation-id="file-upload-input-ref">';
     page.append(btn('bottom-navigation-next-button','Save and Continue',()=>{ const f=document.getElementById('res'); if(!f.files.length) return; S.data.file=f.files[0].name; S.step='q'; render(); })); }
   else if(S.step==='q'){ page.innerHTML='<h2>Application Questions</h2>';
     page.append(popup('auth','Are you legally authorized to work in the country to which you are applying? *',['Yes','No']), popup('veteran','Veteran Status *',['I am not a veteran','I identify as one or more of the classifications of protected veteran','I do not wish to self-identify']));
     page.append(btn('bottom-navigation-next-button','Save and Continue',()=>{ if(!S.data.auth||!S.data.veteran) return; S.step='review'; render(); })); }
   else if(S.step==='review'){ page.innerHTML='<h2>Review</h2>'; page.append(btn('bottom-navigation-next-button','Submit',()=>{
       fetch('/submit',{method:'POST',body:JSON.stringify(S.data)}).then(()=>{app.innerHTML='<h2>Application Submitted</h2><p>Thank you for applying.</p>';}); })); }
 } }
render();
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, body, ctype="application/json"):
        if not isinstance(body, (str, bytes)):
            body = json.dumps(body)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        p, qs = u.path, parse_qs(u.query)
        if p == "/gh-api/acme":
            return self.out(200, {"name": "Acme Corp"})
        if p == "/gh-api/acme/jobs":
            return self.out(200, GH_JOBS)
        if p.startswith("/gh-api/"):
            return self.out(404, {"error": "not found"})
        if p == "/gh-embed":
            return self.out(200, GH_FORM, "text/html")
        if p == "/lever-api/northwind":
            return self.out(200, LEVER_POSTINGS)
        if p.startswith("/lever-api/"):
            return self.out(404, {"ok": False})
        if p.endswith("/apply") and p.startswith("/lever/"):
            return self.out(200, LEVER_FORM, "text/html")
        if p.startswith("/wd/wday/cxs/northwind/External/job/"):
            return self.out(200, WD_DETAIL)
        if p.startswith("/wdjob/"):
            return self.out(200, WD_PAGE, "text/html")
        if p == "/submissions":
            return self.out(200, SUBMISSIONS)
        return self.out(404, "nope", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        p = urlparse(self.path).path
        if p == "/submit":
            SUBMISSIONS.append(json.loads(body or b"{}"))
            return self.out(200, {"ok": True})
        if p == "/wd-account":
            d = json.loads(body)
            ACCOUNTS[d["e"]] = d["p"]
            return self.out(200, {"ok": True})
        if p == "/wd/wday/cxs/northwind/External/jobs":
            return self.out(200, {"total": 1, "jobPostings": [WD_JOB]})
        return self.out(404, {})


def start(port=9100):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    start()
    print("mock sites on http://127.0.0.1:9100")
    threading.Event().wait()
