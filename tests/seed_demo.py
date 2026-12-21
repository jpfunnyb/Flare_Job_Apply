"""Fill a data folder with made-up history so every screen has something to show."""
import json, os, sys, time, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
from jobops import paths
from jobops.db import DB
from jobops.settings import save_profile, save_settings
from jobops.resume import render
from sample_profile import SAMPLE
db = DB()
save_profile(db, SAMPLE)
save_settings(db, {"consent": True, "setup_done": True, "titles": ["Operations Manager", "Logistics Coordinator", "Supply Chain Analyst"],
                   "locations": ["Phoenix, AZ"], "bots": 3})
res = paths.resumes() / "master.pdf"; render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", res)
db.set("resume_file", str(res)); db.set("resume_name", "Jordan_Sample_Master.pdf")
now = time.time()
cos = [("Acme Corp", "workday", "acme/wd5/External"), ("Riverside Health", "workday", "riverside/wd1/Careers"), ("Summit Bank", "icims", "careers-summitbank.icims.com"),
       ("Hartley & Cole LLP", "greenhouse", "hartleycole"), ("Brightpath Schools", "lever", "brightpath"), ("Northwind Logistics", "workday", "northwind/wd5/External"),
       ("Cedar Energy", "greenhouse", "cedarenergy")]
for i, (n, a, t) in enumerate(cos):
    db.x("INSERT INTO companies(name,ats,token,url,watch,last_check,status,open_jobs,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
         (n, a, t, "https://example.com", 1 if i != 4 else 0, now - random.randint(60, 3000), "ok", random.randint(2, 14), now - i * 100))
jobs = [("Acme Corp", "Operations Manager", "applied", 82, 54, ""), ("Northwind Logistics", "Logistics Coordinator", "applied", 77, 48, ""),
        ("Summit Bank", "Operations Analyst", "practiced", 64, None, "practice mode: filled everything, didn't press Submit"),
        ("Riverside Health", "Clinic Operations Lead", "needs_answer", 71, 50, "Are you certified in BLS?"),
        ("Cedar Energy", "Project Coordinator", "review", 68, 41, "Waiting for you to approve the tailored resume"),
        ("Hartley & Cole LLP", "Office Manager", "queued", 63, None, ""), ("Acme Corp", "Warehouse Supervisor", "queued", 59, None, ""),
        ("Riverside Health", "Registered Nurse", "skipped", 22, None, "requires a license you don't list (Registered Nurse)"),
        ("Acme Corp", "Senior Software Engineer", "skipped", 0, None, "title doesn't match your target roles"),
        ("Northwind Logistics", "Fleet Manager", "error", 66, None, "no Next or Submit button found"),
        ("Summit Bank", "Branch Operations Manager", "applied", 74, 44, "")]
for i, (c, t, st, sc, ch, det) in enumerate(jobs):
    jid = db.add_job({"source": "workday", "ext_id": f"demo{i}", "company": c, "title": t, "location": "Phoenix, AZ", "url": "https://example.com/job",
                      "description": "Lead daily operations, build staff schedules, manage vendor relations and budgets. 3+ years of experience required.\nPay: $72,000 - $95,000 per year.",
                      "pay_lo": 72000, "pay_hi": 95000})
    tl = [{"ts": now - 3600 * (i + 2), "text": "Spotted by watcher · posted 14 min earlier", "kind": "info"},
          {"ts": now - 3600 * (i + 2) + 60, "text": f"Scored {sc} · queued", "kind": "wait"}]
    if st in ("applied", "practiced", "review", "needs_answer"):
        tl.append({"ts": now - 3600 * (i + 1), "text": "Resume tailored · 3 changes", "kind": "info"})
    if st == "applied":
        tl.append({"ts": now - 3600 * i - 400, "text": "Submitted", "kind": "done"})
    db.update_job(jid, status=st, score=sc, chance=ch, detail=det, timeline=tl, reasons=["Title match 100%", "Skills in posting: Scheduling, Budgeting, Vendor relations", "Asks 3+ yrs, you have 6"],
                  changes=["Moved “Managed vendor contracts worth $1.2M per year” to the top of Operations Manager", "Put matching skills first: Scheduling, Budgeting", "Dropped “Organized the holiday party for 60 employees” (not relevant here)"],
                  applied_at=(now - 3600 * i) if st == "applied" else None)
    if st in ("applied", "practiced", "review"):
        d = paths.tailored() / str(jid); d.mkdir(parents=True, exist_ok=True)
        out = d / "Jordan_Sample_Resume.pdf"; render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", out); db.update_job(jid, resume_pdf=str(out))
db.x("INSERT INTO questions(key,text,kind,options,job_id,company,created_at) VALUES(?,?,?,?,?,?,?)",
     ("are you certified in bls", "Are you certified in BLS (Basic Life Support)?", "radio", json.dumps(["Yes", "No"]), 4, "Riverside Health", now))
db.x("INSERT INTO questions(key,text,kind,options,job_id,company,created_at) VALUES(?,?,?,?,?,?,?)",
     ("how many years of experience do you have with budgeting", "How many years of experience do you have with budgeting?", "text", "[]", 4, "Riverside Health", now))
db.update_job(4, waiting_on=json.dumps(["are you certified in bls", "how many years of experience do you have with budgeting"]))
for k, t, v in [("are you legally authorized to work in the us", "Are you legally authorized to work in the US?", "Yes"), ("willing to work weekends", "Are you willing to work weekends?", "Yes"),
                ("how did you hear about us", "How did you hear about us?", "Company website")]:
    db.x("INSERT INTO answers VALUES(?,?,?,?)", (k, t, v, now))
for i, (k, t) in enumerate([("applied", "Applied — Summit Bank · Branch Operations Manager"), ("skip", "Skipped Registered Nurse — requires a license"), ("question", "Needs answer — Riverside Health: “Are you certified in BLS?”"),
                            ("watch", "Found 3 new postings at Riverside Health"), ("applied", "Applied — Northwind Logistics · Logistics Coordinator"), ("practice", "Practice run — Summit Bank · Operations Analyst (not submitted)"), ("applied", "Applied — Acme Corp · Operations Manager")]):
    db.x("INSERT INTO events(ts,kind,text,job_id) VALUES(?,?,?,?)", (now - 600 * i, k, t, None))
render.RENDERER.stop()
print("seeded", paths.home())
