"""LinkedIn asks for a login in the middle of a scan: Flare must leave the window open until the person is done.
Uses a fake LinkedIn (password page, then a code page). Needs a screen: xvfb-run on Linux."""
import json, os, signal, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
HOME = os.environ["JOBOPS_HOME"] = tempfile.mkdtemp(prefix="flare_signin_")
os.environ.setdefault("JOBOPS_CHROME", "/usr/bin/google-chrome")
from jobops import paths
from jobops.adapters.linkedin import LinkedIn
from jobops.db import DB
from jobops.engine import Bus, Engine
from jobops.settings import save_profile, save_settings, settings
from sample_profile import SAMPLE

person = {"does": ""}            # what the pretend person is doing right now: "", "password", "code"
hits = []
POLL = "<script>setInterval(async()=>{const d=await(await fetch('/person')).text(); if(d==='%s') location='%s';},300)</script>"
LONG = "<p>" + "Pretend page text. " * 20 + "</p>"
class LI(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]; signed = "li_at=yes" in (self.headers.get("Cookie") or ""); head = {}; code = 200
        if p == "/person": body = person["does"]
        else:
            hits.append(p)
            if p == "/login": body = "<h1>Sign in</h1><input type=email><input type=password>" + POLL % ("password", "/checkpoint/challenge")
            elif p == "/checkpoint/challenge": body = "<h1>Enter the code</h1><input>" + POLL % ("code", "/finish")
            elif p == "/finish": code, body = 302, ""; head = {"Location": "/feed/", "Set-Cookie": "li_at=yes; Path=/; Max-Age=99999"}
            elif not signed: code, body = 302, ""; head = {"Location": "/login"}
            elif p == "/jobs/search/": body = "<main><div data-job-id='1234567'>Operations Manager</div></main>" + LONG
            elif p.startswith("/jobs/view/"): body = "<main><h1>Operations Manager</h1><p>No longer accepting applications</p></main>" + LONG
            else: body = "<h1>Feed</h1>" + LONG
        self.send_response(code)
        for k, v in head.items(): self.send_header(k, v)
        self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(body.encode())
srv = ThreadingHTTPServer(("127.0.0.1", 9107), LI); threading.Thread(target=srv.serve_forever, daemon=True).start()
LinkedIn.BASE = "http://127.0.0.1:9107"

ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {info}"), flush=True)
def wait_for(fn, t=60):
    end = time.time() + t
    while time.time() < end:
        if fn(): return True
        time.sleep(0.3)
    return False
def chromes():
    out = subprocess.run(["ps", "-Ao", "pid,args"], capture_output=True, text=True).stdout
    return [int(l.split()[0]) for l in out.splitlines() if HOME in l and "chrom" in l.lower() and "--type=" not in l and "--user-data-dir" in l]

db, bus = DB(), Bus(); eng = Engine(db, bus)
alerts = []; real = eng.attention
eng.attention = lambda k, t: (alerts.append(k), real(k, t))
save_profile(db, SAMPLE); db.set("resume_file", "sample.pdf")
save_settings(db, {"consent": True, "setup_done": True, "bots": 2, "titles": ["Operations Manager"], "locations": ["Phoenix, AZ"],
                   "remote_ok": False, "linkedin_enabled": True, "notify": False})
state = lambda: [w.get("state") for w in eng.workers.values()]
waiting = lambda: "signin" in state()

# 1) signs in slowly: password, then a code
eng.start()
check("scan notices the login and waits", wait_for(waiting), state())
time.sleep(1); check("person is told", alerts == ["signin"], alerts)
time.sleep(15); check("window stays open while they type", waiting() and chromes() and eng.running, (state(), chromes()))
person["does"] = "password"; wait_for(lambda: "/checkpoint/challenge" in hits); time.sleep(6)
check("still open while they get the code", waiting() and chromes() and eng.running, state())
n = len(hits); person["does"] = "code"
check("scan continues by itself after signing in", wait_for(lambda: "/jobs/search/" in hits[n:]), hits[n:])
check("it then works on the job it found", wait_for(lambda: "/jobs/view/1234567/" in hits), hits[n:])
check("scan completes and closes the browser", wait_for(lambda: not eng.running and not eng.threads and not eng.stopping) and wait_for(lambda: not chromes(), 15), (state(), chromes()))
check("LinkedIn stays turned on", settings(db)["linkedin_enabled"]); check("nothing was skipped", not (db.get("last_scan") or {}).get("note"), db.get("last_scan"))
# 2) next scan: still signed in
person["does"] = ""; alerts.clear(); eng.start()
check("next scan doesn't ask again", wait_for(lambda: not eng.running and not eng.threads) and not alerts, alerts)

def sign_out():
    import shutil; shutil.rmtree(paths.browser_profile("main"), ignore_errors=True)
# 3) skip button
sign_out(); eng.start(); wait_for(waiting); eng.signin_skip.set()
check("Skip finishes the scan without LinkedIn", wait_for(lambda: not eng.running and not eng.threads) and "skipped" in db.get("last_scan")["note"], db.get("last_scan"))
check("LinkedIn is still on for next time", settings(db)["linkedin_enabled"])
# 4) person closes the window
eng.start(); wait_for(waiting); time.sleep(3)
for pid in chromes(): os.kill(pid, signal.SIGTERM)
check("closing the window doesn't break the scan", wait_for(lambda: not eng.running and not eng.threads) and "closed" in db.get("last_scan")["note"], db.get("last_scan"))
# 5) Stop while waiting
eng.start(); wait_for(waiting); t = time.time(); eng.stop(); check("Stop works while waiting", time.time() - t < 20 and not eng.threads, time.time() - t)
# 6) Settings > Sign in
eng.open_linkedin_signin(); wait_for(lambda: chromes(), 20); time.sleep(4)
try: eng.start(); check("a scan can't fight over the open sign-in window", False)
except RuntimeError as e: check("a scan can't fight over the open sign-in window", "signing in" in str(e), e)
check("Settings window stays open", eng.linkedin_window == "open" and chromes())
hits.clear(); person["does"] = "password"; wait_for(lambda: "/checkpoint/challenge" in hits); person["does"] = "code"
check("Settings window closes itself once signed in", wait_for(lambda: eng.linkedin_window is None, 25) and db.get("linkedin_signed_in"))
person["does"] = ""; alerts.clear(); eng.start()
check("a scan right after uses that sign-in", wait_for(lambda: not eng.running and not eng.threads) and not alerts, alerts)
# 7) Settings window closed early
sign_out(); eng.open_linkedin_signin(); wait_for(lambda: chromes(), 20); time.sleep(4)
for pid in chromes(): os.kill(pid, signal.SIGTERM)
check("closing the Settings window is noticed", wait_for(lambda: eng.linkedin_window is None, 15))
print("\nALL PASS" if ok else "\nSOME FAILED"); sys.stdout.flush(); os._exit(0 if ok else 1)
