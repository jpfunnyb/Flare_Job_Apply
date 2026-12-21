"""First-time setup: skipping the resume, then adding it later; and the normal way with a resume."""
import json, os, sys, tempfile, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ["JOBOPS_HOME"] = tempfile.mkdtemp(prefix="flare_setup_")
from playwright.sync_api import sync_playwright
from jobops.browser import launch_browser
from jobops.db import DB
from jobops.engine import Bus, Engine
from jobops.resume import render
from jobops.server import App, factory_reset, serve
from sample_profile import SAMPLE
ok = True
def check(n, c, info=""):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {info}"))
db, bus = DB(), Bus(); eng = Engine(db, bus); app = App(db, eng, bus)
srv, port = serve(app, 8781); eng.port = port
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{port}/"
pdf = Path(os.environ["JOBOPS_HOME"]) / "sample.pdf"
render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", pdf)
shots = os.environ.get("FLARE_SHOTS")

def finish(pg, tutorial=False):
    pg.wait_for_selector("#w-titles"); pg.fill("#w-titles", "Office Manager"); pg.click('[data-act="wsearch"]')
    pg.wait_for_selector(".wc")
    for c in pg.query_selector_all(".wc"): c.check()
    pg.click("#wcons"); pg.click('[data-act="wfinish"]'); pg.wait_for_selector('[data-act="wdone"]')
    if shots: pg.screenshot(path=shots + "/tut_offer.png")
    if not tutorial: pg.click('[data-act="wdone"]'); pg.wait_for_timeout(1200)

with sync_playwright() as p:
    br = launch_browser(p, headless=True); pg = br.new_page(viewport={"width": 1180, "height": 820}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B); pg.click('[data-act="wnext"]')
    pg.wait_for_selector("text=Skip for now")
    if shots: pg.wait_for_timeout(300); pg.screenshot(path=shots + "/skip1.png")
    pg.click("text=Skip for now"); pg.wait_for_selector("text=About you")
    if shots: pg.screenshot(path=shots + "/skip2.png")
    pg.click('[data-act="wdetails"]')
    finish(pg)
    check("skipping finishes setup on Home", pg.url.endswith("#/home"), pg.url)
    check("Home asks for the resume and offers no scan", "add your resume" in pg.inner_text("#view").lower() and not pg.query_selector('[data-act="start"]'), pg.inner_text("#view")[:200])
    if shots: pg.screenshot(path=shots + "/skip3.png")
    try: eng.start(); check("can't scan without a resume", False)
    except RuntimeError as e: check("can't scan without a resume", "resume" in str(e), e)
    pg.reload(); pg.wait_for_timeout(1000)
    check("setup doesn't come back after a restart", pg.url.endswith("#/home"), pg.url)
    pg.click("text=Add my resume"); pg.wait_for_selector("input[type=file]", state="attached")
    pg.set_input_files("input[type=file]", str(pdf)); pg.wait_for_timeout(2500)
    pg.goto(B + "#/home"); pg.wait_for_timeout(1000)
    check("adding it later unlocks the scan", pg.query_selector('[data-act="start"]'), pg.inner_text("#view")[:200])
    check("name and email came from the resume", db.get("profile")["contact"].get("first_name") == "Jordan" and "@" in db.get("profile")["contact"].get("email", ""))
    # the normal way
    factory_reset(app); render.render_pdf(json.loads(json.dumps(SAMPLE)), "ats", pdf)
    pg.goto("about:blank"); pg.goto(B); pg.click('[data-act="wnext"]'); pg.wait_for_selector("text=Skip for now")
    pg.set_input_files("input[type=file]", str(pdf)); pg.wait_for_selector("text=Is this right?")
    pg.fill('[data-c="email"]', ""); pg.click('[data-act="wdetails"]'); pg.wait_for_timeout(600)
    check("with a resume, name and email are still required", pg.query_selector("#w-auth"))
    pg.fill('[data-c="email"]', "jordan.sample@example.com"); pg.click('[data-act="wdetails"]')
    finish(pg)
    check("normal setup still ends on Where to apply", pg.url.endswith("#/where"), pg.url)
    # the tutorial, from the setup offer, the way a person would click through it
    factory_reset(app); pg.goto("about:blank"); pg.goto(B); pg.click('[data-act="wnext"]'); pg.click("text=Skip for now"); pg.click('[data-act="wdetails"]')
    finish(pg, tutorial=True)
    before = {t: db.one(f"SELECT COUNT(*) n FROM {t}")["n"] for t in ("jobs", "companies", "questions", "answers")}
    snap = lambda n: shots and (pg.wait_for_timeout(250), pg.screenshot(path=f"{shots}/tut_{n}.png", full_page=True))
    pg.click('[data-act="tutOpen"]'); pg.wait_for_selector("text=pretend scan"); snap("1intro")
    pg.click("text=Start the tutorial"); pg.wait_for_selector("text=What job does Jordan want"); snap("2job")
    pg.click('[data-k="warehouse"]'); snap("3company"); pg.click("text=Add >> nth=-1")
    pg.wait_for_selector("text=Flare is ready"); snap("4start"); pg.click('[data-s="scan"]')
    pg.wait_for_timeout(2200); snap("5scan")
    pg.wait_for_selector("text=Flare never guesses", timeout=20000); snap("6question"); pg.click('[data-a="No"]')
    pg.wait_for_selector("text=Scan complete", timeout=10000); snap("7complete"); pg.click("text=See what it filled out")
    body = pg.inner_text("#view"); snap("8check")
    check("tutorial form shows the picked job, name and the person's own answer", all(x in body for x in ("Warehouse Worker", "Jordan_Warehouse_Worker.pdf", "your answer", "not sent")) and pg.inner_text(".ff:last-child .fi") == "No", body)
    pg.click("text=Looks good"); snap("9done"); check("ends by asking for the resume when there isn't one", "Add my resume" in pg.inner_text("#view"))
    after = {t: db.one(f"SELECT COUNT(*) n FROM {t}")["n"] for t in before}
    check("tutorial saved nothing and started no bots", before == after and not eng.running and not db.get("resume_file"), after)
    pg.click("text=Add my resume"); pg.wait_for_timeout(800); check("goes to the resume page", pg.url.endswith("#/resume"), pg.url)
    pg.goto(B + "#/home"); pg.wait_for_timeout(800); check("Home stops offering it afterwards", "New here?" not in pg.inner_text("#view"))
    pg.goto(B + "#/settings"); pg.click('[data-act="tutOpen"]'); pg.click("text=Start the tutorial"); pg.click('[data-k="office"]'); pg.click("text=Add >> nth=-1"); pg.click('[data-s="scan"]')
    pg.wait_for_timeout(900); pg.click("text=Leave tutorial"); pg.wait_for_timeout(5000)
    check("can replay it from Settings and leave halfway", pg.url.endswith("#/home") and "pretend" not in pg.inner_text("#view").lower(), pg.url)
    check("no page errors", not errs, errs)
    br.close()
print("\nALL PASS" if ok else "\nSOME FAILED")
sys.stdout.flush(); os._exit(0 if ok else 1)
