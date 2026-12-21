"""Pop-up alerts: the in-app bar, the window's own pop-up when you're in another app, and the Windows fallback when the window is closed.
Run after seeding: JOBOPS_HOME=<folder> python tests/seed_demo.py, then python tests/test_notify.py"""
import os, sys, time, threading, json
os.environ.setdefault("JOBOPS_HOME", __import__("tempfile").mkdtemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from jobops.db import DB
from jobops.engine import Bus, Engine
from jobops.server import App, serve
import jobops.notify as N
sent = []
N.windows_toast = lambda t, b, u: sent.append((t, b, u)) or True
db = DB(); bus = Bus(); eng = Engine(db, bus); app = App(db, eng, bus)
srv, port = serve(app, 8774); eng.port = port
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{port}"
from playwright.sync_api import sync_playwright
ok = lambda n, c: print(("PASS " if c else "FAIL ") + n)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("JOBOPS_CHROME") or None)
    ctx = br.new_context(viewport={"width": 1280, "height": 800})
    ctx.grant_permissions(["notifications"], origin=B)
    ctx.add_init_script("""window.__pops=[]; const RealN=window.Notification;
      window.Notification = function(t,o){ window.__pops.push([t,o&&o.body]); this.close=()=>{}; };
      window.Notification.permission='granted'; window.Notification.requestPermission=async()=>'granted';
      window.__away=false; document.hasFocus=()=>!window.__away;""")
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/#/home"); pg.wait_for_timeout(1500)
    ok("page registered as pop-up capable", len(eng.pop_streams) == 1)
    # 1) in the app: bar at the top, no Windows pop-up
    eng.attention("question", "Riverside Health asked: “Do you have a valid driver's license?”")
    pg.wait_for_timeout(1200)
    bar = pg.inner_text("#attn")
    ok("bar shows in app", "Flare needs you" in bar and "driver" in bar and "Answer now" in bar)
    ok("no pop-up while in the app", pg.evaluate("window.__pops.length") == 0)
    ok("server didn't send its own pop-up (window handles it)", len(sent) == 0)
    pass
    pg.click("#attn a"); pg.wait_for_timeout(1000)
    ok("button takes you to Questions", pg.url.endswith("#/questions") and pg.is_hidden("#attn"))
    # 2) in another app: Windows pop-up from the window
    pg.goto(B + "/#/home"); pg.wait_for_timeout(800)
    pg.evaluate("window.__away=true")
    eng.attention("review", "Cedar Energy · Project Coordinator")
    pg.wait_for_timeout(1200)
    pops = pg.evaluate("window.__pops")
    ok("pop-up shown when away", len(pops) == 1 and pops[0][0] == "A resume is ready for you to check" and "Click here" in pops[0][1])
    ok("bar also waiting when you come back", "resume" in pg.inner_text("#attn").lower())
    # Later hides it
    pg.click("#attn .x"); pg.wait_for_timeout(500)
    ok("Later hides the bar", pg.is_hidden("#attn"))
    # 3) window closed: Flare sends the Windows pop-up itself
    pg.close(run_before_unload=True); time.sleep(1.5)
    ok("window closed -> no capable pages", len(eng.pop_streams) == 0)
    eng.attention("action", "Acme Corp: check your email and click the link they sent")
    ok("server sent Windows pop-up", len(sent) == 1 and sent[0][2].endswith("#/applications/needs"))
    eng.attention("action", "Acme Corp: again")
    ok("no pop-up spam within 90s", len(sent) == 1)
    # settings off -> nothing
    from jobops.settings import save_settings
    save_settings(db, {"notify": False}); eng._last_toast = {}
    eng.attention("question", "x")
    ok("turned off -> no pop-up", len(sent) == 1)
    print("errors", errs)
    br.close()
print("toast xml sample:", N.toast_xml("A & B", "say \"hi\" <now>", "http://127.0.0.1:8765/#/questions")[:200])
