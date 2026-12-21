"""A scan: Start checks every company, applies to what fits, then stops by itself, closes the bot
browsers and reports "Scan complete". Starting again right after must open the browsers again."""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ["JOBOPS_HOME"] = tempfile.mkdtemp(prefix="flare_scan_")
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
Greenhouse.API = "http://127.0.0.1:9100/gh-api"; Greenhouse.EMBED = "http://127.0.0.1:9100/gh-embed"
Lever.API = "http://127.0.0.1:9100/lever-api"; Workday.HOST = "http://127.0.0.1:9100/wd"
ok = True
def check(name, cond, info=""):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {info}"))
def wait_for(fn, t=240):
    end = time.time() + t
    while time.time() < end:
        if fn(): return True
        time.sleep(0.5)
    return False
def chromes():
    out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    return sum(1 for l in out.lower().splitlines() if "chrome" in l and "--type=" not in l and os.environ["JOBOPS_HOME"].lower() in l or
               ("chrome" in l and "--type=" not in l and "playwright" in l))

mock_sites.start()
db, bus = DB(), Bus()
eng = Engine(db, bus)
events = []
import threading
def listen():
    seq = bus.seq
    while True:
        items, seq = bus.wait(seq, 5)
        events.extend(k for _, k, _ in items)
threading.Thread(target=listen, daemon=True).start()
save_profile(db, SAMPLE)
save_settings(db, {"consent": True, "setup_done": True, "practice_mode": True, "bots": 2, "delay_min": 1, "delay_max": 2,
                   "show_browsers": False, "titles": ["Operations Manager", "Logistics Coordinator", "Supply Chain Analyst"],
                   "locations": ["Phoenix, AZ"], "remote_ok": True, "min_score": 40, "desired_salary": 85000, "notify": False})
resume = paths.resumes() / "master.pdf"
render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", resume)
db.set("resume_file", str(resume))
eng._add_company("Acme Corp", "greenhouse", "acme", "http://127.0.0.1:9100/gh/acme")
eng._add_company("Northwind", "lever", "northwind", "http://127.0.0.1:9100/lever/northwind")
eng._add_company("Northwind Logistics", "workday", "northwind/wd5/External", "http://northwind.wd5.myworkdayjobs.com/External")

t0 = time.time()
eng.start()
check("scan finishes by itself", wait_for(lambda: "scan_done" in events), db.q("SELECT title,status FROM jobs"))
check("bots stop after the scan", wait_for(lambda: not eng.running and not eng.stopping and not eng.threads, 60))
ls = db.get("last_scan") or {}
print("  summary:", ls)
check("summary counts the jobs", ls.get("found") == 5 and ls.get("practice", 0) >= 2 and ls.get("needs_you", 0) >= 1 and ls.get("skipped") == 2, ls)
check("bot threads all ended (browsers closed)", eng._wait_closed(5))
snap = eng.snapshot()
check("app shows last scan", snap["last_scan"] and snap["running"] is False and snap["stopping"] is False)

# start again straight away, like pressing Start right after Stop
eng.start(); time.sleep(0.5)
eng.stop()                       # Stop...
threading.Thread(target=eng.stop, daemon=True).start()
events.clear()
db.x("UPDATE jobs SET status='queued' WHERE status='practiced'")
eng.start()                      # ...and Start again immediately
check("new scan opens its browsers again", wait_for(lambda: any(w.get("state") == "working" for w in eng.workers.values()), 90),
      [dict(w) for w in eng.workers.values()])
check("second scan completes too", wait_for(lambda: "scan_done" in events))
wait_for(lambda: not eng.running and not eng.threads, 60)
print("\nALL PASS" if ok else "\nSOME CHECKS FAILED")
sys.stdout.flush(); os._exit(0 if ok else 1)
