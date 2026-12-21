"""End-to-end: watchers find jobs on the fake sites, the scorer filters them, bots tailor
resumes and fill real forms (Greenhouse, Lever, Workday-style), unanswerable questions go
to the inbox, and answering requeues the job."""
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
HOME = Path(tempfile.mkdtemp(prefix="jobops_e2e_"))
os.environ["JOBOPS_HOME"] = str(HOME)
os.environ.setdefault("JOBOPS_CHROME", "/usr/bin/google-chrome")

import mock_sites
from jobops import forms, paths
from jobops.adapters.greenhouse import Greenhouse
from jobops.adapters.lever import Lever
from jobops.adapters.workday import Workday
from jobops.db import DB
from jobops.engine import Bus, Engine
from jobops.resume import render
from jobops.settings import save_profile, save_settings
from sample_profile import SAMPLE

forms.SPEED["factor"] = 0.15
Greenhouse.API = "http://127.0.0.1:9100/gh-api"
Greenhouse.EMBED = "http://127.0.0.1:9100/gh-embed"
Lever.API = "http://127.0.0.1:9100/lever-api"
Workday.HOST = "http://127.0.0.1:9100/wd"

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {info}"))


def wait_for(fn, timeout=150, every=1.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(every)
    return False


mock_sites.start()
db = DB()
bus = Bus()
eng = Engine(db, bus)
save_profile(db, SAMPLE)
save_settings(db, {"consent": True, "setup_done": True, "practice_mode": False, "bots": 2, "delay_min": 1, "delay_max": 2,
                   "show_browsers": False, "titles": ["Operations Manager", "Logistics Coordinator", "Supply Chain Analyst"],
                   "locations": ["Phoenix, AZ"], "remote_ok": True, "min_score": 40, "desired_salary": 85000, "template": "ats",
                   "keep_watching": True})
resume = paths.resumes() / "master.pdf"
render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", resume)
db.set("resume_file", str(resume))

eng._add_company("Acme Corp", "greenhouse", "acme", "http://127.0.0.1:9100/gh/acme")
eng._add_company("Northwind", "lever", "northwind", "http://127.0.0.1:9100/lever/northwind")
eng._add_company("Northwind Logistics", "workday", "northwind/wd5/External", "http://northwind.wd5.myworkdayjobs.com/External")
eng.watch_cycle()

jobs = {j["title"]: j for j in db.q("SELECT * FROM jobs")}
check("found 5 jobs across 3 sites", len(jobs) == 5, list(jobs))
check("ops manager queued", jobs["Operations Manager"]["status"] == "queued", jobs["Operations Manager"])
check("nurse job skipped for license", jobs["Registered Nurse - Clinic Operations"]["status"] == "skipped"
      and "license" in jobs["Registered Nurse - Clinic Operations"]["detail"], jobs["Registered Nurse - Clinic Operations"]["detail"])
check("software job skipped for title", jobs["Senior Software Engineer"]["status"] == "skipped", jobs["Senior Software Engineer"])
check("lever job queued", jobs["Logistics Coordinator"]["status"] == "queued", jobs["Logistics Coordinator"])
check("workday job queued", jobs["Supply Chain Analyst"]["status"] == "queued", jobs["Supply Chain Analyst"])
check("pay parsed from posting", jobs["Operations Manager"]["pay_lo"] == 78000, jobs["Operations Manager"]["pay_lo"])

eng.start()
done = lambda: not db.q("SELECT 1 FROM jobs WHERE status IN ('queued','applying')")
check("bots finished first pass", wait_for(done, 240), db.q("SELECT title,status,detail FROM jobs"))

st = {j["title"]: j for j in db.q("SELECT * FROM jobs")}
subs = json.loads(urllib.request.urlopen("http://127.0.0.1:9100/submissions").read())
print("  statuses:", {k: (v["status"], v["detail"][:80]) for k, v in st.items()})

lev = next((s for s in subs if s.get("site") == "lever"), None)
check("lever application submitted", st["Logistics Coordinator"]["status"] == "applied" and lev, st["Logistics Coordinator"]["detail"])
if lev:
    check("lever fields correct", lev["name"] == "Jordan Sample" and lev["email"] == "jordan.sample@example.com"
          and lev["resume"] == "Jordan_Sample_Resume.pdf" and lev["cards[0]"] == "5+ years" and lev["org"] == "Northwind Logistics", lev)

wd = next((s for s in subs if s.get("site") == "workday"), None)
check("workday application submitted", st["Supply Chain Analyst"]["status"] == "applied" and wd, st["Supply Chain Analyst"]["detail"])
if wd:
    check("workday account + popups", wd.get("account") == "jordan.sample@example.com" and wd.get("state") == "Arizona"
          and wd.get("auth") == "Yes" and wd.get("first") == "Jordan" and wd.get("file", "").endswith(".pdf")
          and wd.get("veteran") == "I do not wish to self-identify" and wd.get("source"), wd)
    check("workday account saved locally", db.one("SELECT * FROM accounts") is not None)

gh = st["Operations Manager"]
check("greenhouse job waits on forklift question", gh["status"] == "needs_answer" and "forklift" in gh["detail"].lower(), gh["detail"])
q = db.one("SELECT * FROM questions WHERE answered=0")
check("question in inbox with options", q and json.loads(q["options"]) == ["Yes", "No"], q)
check("tailored resume made", gh["resume_pdf"] and Path(gh["resume_pdf"]).exists())
check("tailor notes saved", len(json.loads(gh["changes"] or "[]")) >= 1, gh["changes"])

# answer it like the inbox does
db.x("INSERT INTO answers(key,text,value,updated_at) VALUES(?,?,?,?)", (q["key"], q["text"], "No", time.time()))
db.x("UPDATE questions SET answered=1 WHERE id=?", (q["id"],))
eng.requeue_answered()
check("answered job back in queue", db.job(gh["id"])["status"] == "queued")
check("greenhouse applied after answer", wait_for(lambda: db.job(gh["id"])["status"] in ("applied", "error", "needs_answer"), 150)
      and db.job(gh["id"])["status"] == "applied", db.job(gh["id"])["detail"])
subs = json.loads(urllib.request.urlopen("http://127.0.0.1:9100/submissions").read())
g = next((s for s in subs if s.get("site") == "greenhouse"), None)
if g:
    check("greenhouse fields correct", g["first"] == "Jordan" and g["email"] == "jordan.sample@example.com" and g["auth"] == "Yes"
          and g["spons"] == "No" and g["forklift"] == "no" and g["consent"] and g["file"].endswith(".pdf")
          and g["location"].startswith("Phoenix, Arizona") and g["salary"] == "87000" and g["gender"] == "Decline To Self Identify", g)
check("screenshot saved", db.job(gh["id"])["screenshot"] and Path(db.job(gh["id"])["screenshot"]).exists())
check("timeline recorded", len(db.job(gh["id"])["timeline"]) >= 3, db.job(gh["id"])["timeline"])
check("events logged", db.one("SELECT COUNT(*) n FROM events")["n"] >= 5)

# practice mode never submits
before = len(subs)
db.x("UPDATE jobs SET status='queued', applied_at=NULL WHERE title='Logistics Coordinator'")
save_settings(db, {"practice_mode": True})
check("practice run completes", wait_for(lambda: db.one("SELECT status FROM jobs WHERE title='Logistics Coordinator'")["status"] == "practiced", 120))
subs = json.loads(urllib.request.urlopen("http://127.0.0.1:9100/submissions").read())
check("practice mode submitted nothing", len(subs) == before, len(subs))

eng.stop()
render.RENDERER.stop()
print("\nALL PASS" if ok else "\nSOME FAILED")
shutil.rmtree(HOME, ignore_errors=True)
sys.stdout.flush(); os._exit(0 if ok else 1)      # skip teardown: browser threads can crash it
