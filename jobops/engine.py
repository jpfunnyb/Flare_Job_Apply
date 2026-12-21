"""The engine: watchers find jobs, the scorer filters them, and a pool of bots applies.

Threads:
  scheduler  - checks watched companies on a timer, scores new jobs, re-queues answered ones
  bot 1..N   - each owns a browser; takes the best queued job, tailors the resume, applies
"""
import json
import random
import re
import secrets
import string
import threading
import time
import traceback
from collections import deque
from datetime import datetime, timedelta

from . import paths
from .adapters.base import ApplyContext, slugs
from .adapters.detect import ADAPTERS, adapter, company_name_from_token, detect
from .adapters.linkedin import SignInNeeded
from .ai import AI
from .answers import Answerer, qkey
from .browser import prep, launch_browser, launch_profile
from .forms import pause
from .resume import render, tailor as tailor_mod
from .resume.parse import profile_text
from .scoring import evaluate, title_match
from .settings import profile as get_profile, settings as get_settings

APPLY_SOURCES = ("greenhouse", "lever", "workday", "icims", "linkedin", "generic")


class Bus:
    """Fan-out of live events to every open dashboard."""

    def __init__(self):
        self.cond = threading.Condition()
        self.items = deque(maxlen=400)
        self.seq = 0

    def publish(self, kind, data):
        with self.cond:
            self.seq += 1
            self.items.append((self.seq, kind, data))
            self.cond.notify_all()

    def wait(self, after, timeout=15.0):
        with self.cond:
            self.cond.wait_for(lambda: self.seq > after, timeout)
            return [i for i in self.items if i[0] > after], self.seq


class Engine:
    def __init__(self, db, bus):
        self.db, self.bus = db, bus
        self.lock = threading.RLock()
        self.running = False
        self.paused = False
        self.stop_evt = threading.Event()
        self.workers = {}          # n -> state dict
        self.threads = {}          # n -> Thread
        self.retire = set()
        self.blocked_until = {}    # source -> timestamp
        self.sched = None
        self.watch = {"running": False, "last": None, "next": None, "note": ""}
        self.discovery = {"running": False, "note": "", "found": 0}
        self.scout = {"last": 0, "note": ""}
        self.linkedin_window = None
        self.li_skip = ""          # why LinkedIn is being left out of this scan
        self.signin_skip = threading.Event()
        self.signin_show = threading.Event()
        self.pop_streams = set()
        self.streams = set()       # every open Flare window
        self.scan = {}
        self.closing = []
        self.stopping = False   # open dashboard windows that can show pop-ups themselves
        self._last_toast = {}
        self.port = 8765

    # ------------------------------------------------------------------ live feed
    def log(self, kind, text, job_id=None):
        self.db.event(kind, text, job_id)
        self.bus.publish("event", {"ts": time.time(), "kind": kind, "text": text, "job_id": job_id})

    def changed(self):
        self.bus.publish("state", None)

    # ------------------------------------------------------------------ "I need you" alerts
    ATTN = {
        "question": ("questions", "Flare needs your answer", "Answer now"),
        "review": ("applications/review", "A resume is ready for you to check", "Check it"),
        "action": ("applications/needs", "A job application needs you", "See what to do"),
        "signin": ("home", "Sign in to LinkedIn", "See what to do"),
    }

    def attention(self, kind, text):
        """Tell the person Flare is waiting on them: a bar in the app, and a Windows pop-up if they're elsewhere."""
        route, title, button = self.ATTN[kind]
        c = self.snapshot()["counts"]
        n = {"question": c["needs_answer"], "review": c["review"], "action": c["needs_action"], "signin": 1}[kind]
        more = {"question": "questions", "review": "resumes", "action": "jobs", "signin": ""}[kind]
        body = text + (f" ({n} {more} waiting)" if n > 1 else "")
        payload = {"kind": kind, "title": title, "text": body, "route": route, "button": button, "ts": time.time()}
        self.bus.publish("attention", payload)
        s = get_settings(self.db)
        if not s.get("notify", True):
            return
        # the open dashboard shows its own pop-ups; only step in when no window can
        if self.pop_streams:
            return
        now = time.time()
        if now - self._last_toast.get(kind, 0) < 90:      # don't stack pop-ups for a burst of the same thing
            return
        self._last_toast[kind] = now
        from .notify import windows_toast
        windows_toast(title, body, f"http://127.0.0.1:{self.port}/#/{route}")

    def _w(self, n, **kw):
        with self.lock:
            self.workers.setdefault(n, {"n": n, "state": "starting", "pct": 0, "step": "", "job_id": None,
                                        "company": "", "title": "", "ats": "", "since": time.time()})
            self.workers[n].update(kw)
        self.changed()

    # ------------------------------------------------------------------ control
    def start(self):
        s = get_settings(self.db)
        if not s.get("consent"):
            raise RuntimeError("Accept the safety notice first (Settings > Safety).")
        if not self.db.get("resume_file"):
            raise RuntimeError("Add your master resume first (Resume page).")
        who = get_profile(self.db).get("contact") or {}
        if not who.get("first_name") or not who.get("email"):      # setup can be skipped, so check here too
            raise RuntimeError("Add your first name and email first (My resume page).")
        with self.lock:
            if self.running:
                self.paused = False
                self.changed()
                return
        if self.linkedin_window:
            raise RuntimeError("Finish signing in to LinkedIn first, or close that window.")
        # the last scan's browsers must be fully closed first, or the new Chrome can't open the same sign-in
        if not self._wait_closed(45):
            raise RuntimeError("Flare is still closing the last scan's browser windows. Try again in a few seconds.")
        with self.lock:
            if self.running:
                return
            self.running, self.paused = True, False
            self.scan = {"started": time.time(), "watch_done": False,
                         "scout_done": not (s.get("linkedin_enabled") and "linkedin" not in self.blocked_until),
                         "keep": bool(s.get("keep_watching"))}
            self.li_skip = ""
            self.signin_skip.clear()
            self.scout["last"] = 0          # a scan always searches LinkedIn once
            self.db.set("last_watch", 0)    # and checks every company once
            self.stop_evt.clear()
            self.retire.clear()
            self.sched = threading.Thread(target=self._scheduler, daemon=True, name="scheduler")
            self.sched.start()
            self._resize(int(s.get("bots", 2)))
        self.log("system", "Started" + (" in practice mode (forms are filled, nothing is submitted)" if s.get("practice_mode") else ""))

    def pause(self):
        self.paused = True
        self.log("system", "Paused all bots")

    def resume(self):
        if not self.running:
            return self.start()
        self.paused = False
        self.log("system", "Resumed")

    def stop(self, quiet=False):
        with self.lock:
            if not self.running:
                return
            self.running = False
            self.stop_evt.set()
            self.stopping = True
        if not quiet:
            self.log("system", "Stopping… bots finish the page they're on and close their browsers")
        self.changed()
        try:
            for t in list(self.threads.values()):
                t.join(timeout=30)
            self.closing = [t for t in self.threads.values() if t.is_alive()]
            self.threads.clear()
            self.workers.clear()
        finally:
            self.stopping = False
            self.changed()

    def _wait_closed(self, secs):
        """True once every bot (and its browser) from the last scan has shut down."""
        end = time.time() + secs
        while time.time() < end:
            alive = [t for t in list(self.threads.values()) + self.closing if t.is_alive()]
            if not alive and not self.stopping:
                self.closing = []
                return True
            time.sleep(0.3)
        return False

    # ------------------------------------------------------------------ "scan complete"
    def _scan_check(self):
        """A scan is done when every company was checked, LinkedIn was searched, and nothing is left to apply to."""
        sc = self.scan
        if not self.running or self.paused or sc.get("keep") or not sc.get("watch_done") or not sc.get("scout_done"):
            return
        blocked = [src for src, until in self.blocked_until.items() if until > time.time()]
        cond, args = "status IN ('queued','new','applying')", []
        if blocked:
            cond += f" AND source NOT IN ({','.join('?' * len(blocked))})"
            args = blocked
        if self.li_skip or not get_settings(self.db).get("linkedin_enabled"):
            cond += " AND source!='linkedin'"
        if self.db.one(f"SELECT COUNT(*) n FROM jobs WHERE {cond}", args)["n"]:
            return
        with self.lock:
            busy = any(w.get("state") in ("working", "starting", "signin") for w in self.workers.values())
        if busy or self.watch.get("running") or sc.get("done"):
            return
        sc["done"] = True
        capped = self.db.applied_today() >= int(get_settings(self.db).get("daily_cap", 40))
        self.finish_scan("Daily limit reached" if capped else self.li_skip)

    def finish_scan(self, note=""):
        t0 = self.scan.get("started") or time.time()
        rows = self.db.q("SELECT status, COUNT(*) n FROM jobs WHERE updated_at>=? OR found_at>=? GROUP BY status", (t0, t0))
        c = {r["status"]: r["n"] for r in rows}
        found = self.db.one("SELECT COUNT(*) n FROM jobs WHERE found_at>=?", (t0,))["n"]
        summary = {"ts": time.time(), "minutes": max(1, round((time.time() - t0) / 60)), "found": found,
                   "sent": c.get("applied", 0), "practice": c.get("practiced", 0),
                   "needs_you": c.get("needs_answer", 0) + c.get("review", 0) + c.get("needs_action", 0),
                   "skipped": c.get("skipped", 0), "errors": c.get("error", 0), "note": note}
        self.db.set("last_scan", summary)
        bits = [f"{summary['sent']} sent" if summary["sent"] else "", f"{summary['practice']} practice runs" if summary["practice"] else "",
                f"{summary['needs_you']} need you" if summary["needs_you"] else ""]
        self.log("system", "Scan complete" + (": " + ", ".join(b for b in bits if b) if any(bits) else ""))
        self.bus.publish("scan_done", summary)
        if not self.pop_streams and get_settings(self.db).get("notify", True):
            from .notify import windows_toast
            windows_toast("Flare scan complete", ", ".join(b for b in bits if b) or "Nothing new to apply to right now.",
                          f"http://127.0.0.1:{self.port}/#/home")
        threading.Thread(target=self.stop, kwargs={"quiet": True}, daemon=True).start()

    def set_bots(self, n):
        n = max(1, min(8, int(n)))
        if self.running:
            self._resize(n)
        self.changed()

    def _resize(self, n):
        with self.lock:
            alive = sorted(k for k, t in self.threads.items() if t.is_alive() and k not in self.retire)
            for k in alive[n:]:
                self.retire.add(k)
                self._w(k, state="retiring", step="Finishing current job")
            for k in range(1, n + 1):
                if k in self.retire:
                    self.retire.discard(k)
                t = self.threads.get(k)
                if not t or not t.is_alive():
                    t = threading.Thread(target=self._bot, args=(k,), daemon=True, name=f"bot-{k}")
                    self.threads[k] = t
                    self._w(k, state="starting", step="Opening browser")
                    t.start()

    def _sleep(self, secs, n=None):
        end = time.time() + secs
        while time.time() < end and not self.stop_evt.is_set() and (n is None or n not in self.retire):
            time.sleep(0.5)

    # ------------------------------------------------------------------ scheduler
    def _scheduler(self):
        while not self.stop_evt.is_set():
            try:
                s = get_settings(self.db)
                interval = max(15, int(s.get("watch_interval_min", 60))) * 60
                last = self.db.get("last_watch", 0) or 0
                if time.time() - last >= interval and not self.paused:
                    self.watch_cycle()
                self.scan["watch_done"] = True
                self.watch["next"] = (self.db.get("last_watch", 0) or 0) + interval
                self.requeue_answered()
                self._scan_check()
            except Exception as e:
                self.log("error", f"Watcher error: {e}")
            self._sleep(5)

    def watch_cycle(self, only_company=None):
        """Check watched companies for new postings, score them, queue the good ones."""
        if self.watch["running"]:
            return
        self.watch["running"] = True
        self.changed()
        try:
            s, prof = get_settings(self.db), get_profile(self.db)
            titles = (s.get("titles") or prof.get("titles") or [])[:6]
            ai = AI(s.get("ai_key"), s.get("ai_model"))
            where = "watch=1" if only_company is None else "id=?"
            comps = self.db.q(f"SELECT * FROM companies WHERE {where}", () if only_company is None else (only_company,))
            new_total = 0
            for c in comps:
                if self.stop_evt.is_set() and only_company is None:
                    break
                ad = ADAPTERS.get(c["ats"])
                if not ad or c["ats"] in ("linkedin", "generic"):
                    continue
                try:
                    jobs = ad.discover(c, titles, limit=int(s.get("max_jobs_per_company", 25)) * 2)
                    new_ids = [jid for jid in (self.db.add_job(j) for j in jobs) if jid]
                    self.db.x("UPDATE companies SET last_check=?, status=?, open_jobs=? WHERE id=?",
                              (time.time(), "ok", len(jobs), c["id"]))
                    if new_ids:
                        new_total += len(new_ids)
                        self.log("watch", f"Found {len(new_ids)} new posting{'s' if len(new_ids) != 1 else ''} at {c['name']}")
                except Exception as e:
                    self.db.x("UPDATE companies SET last_check=?, status=? WHERE id=?", (time.time(), f"error: {str(e)[:120]}", c["id"]))
                    self.log("error", f"Couldn't check {c['name']}: {str(e)[:100]}")
            self.score_new(s, prof, ai)
            if only_company is None:
                self.db.set("last_watch", time.time())
                self.watch["last"] = time.time()
            self.watch["note"] = f"{len(comps)} companies checked, {new_total} new postings"
        finally:
            self.watch["running"] = False
            self.changed()

    def score_new(self, s=None, prof=None, ai=None):
        s = s or get_settings(self.db)
        prof = prof or get_profile(self.db)
        ai = ai or AI(s.get("ai_key"), s.get("ai_model"))
        titles = [t for t in (s.get("titles") or []) + (prof.get("titles") or []) if t]
        rows = self.db.q("SELECT id FROM jobs WHERE status='new' AND COALESCE(description,'')!='' ORDER BY found_at LIMIT 500")
        queued = 0
        for r in rows:
            j = self.db.job(r["id"])
            # cheap filter first so AI isn't paid to read obviously unrelated jobs
            if titles and title_match(j["title"], titles) < 0.34:
                self.db.update_job(j["id"], status="skipped", score=0, detail="title doesn't match your target roles",
                                   reasons=["Title doesn't match your roles"])
                continue
            ev = evaluate(j, prof, s, ai)
            upd = dict(score=ev["score"], chance=ev["chance"], reasons=ev["reasons"], pay_lo=j.get("pay_lo"), pay_hi=j.get("pay_hi"))
            if ev["blocker"]:
                upd.update(status="skipped", detail=ev["blocker"])
            elif ev["score"] < int(s.get("min_score", 55)):
                upd.update(status="skipped", detail=f"fit {ev['score']} is under your minimum {s.get('min_score')}")
            else:
                upd.update(status="queued", detail="")
                queued += 1
            self.db.update_job(j["id"], **upd)
            if upd["status"] == "queued":
                self.db.timeline(j["id"], f"Scored {ev['score']}" + (f", interview chance {ev['chance']}%" if ev["chance"] is not None else "") + " · queued")
        if queued:
            self.log("watch", f"Queued {queued} job{'s' if queued != 1 else ''} that fit")
        self.changed()
        return queued

    def requeue_answered(self):
        for j in self.db.q("SELECT id, waiting_on FROM jobs WHERE status='needs_answer'"):
            keys = json.loads(j["waiting_on"] or "[]")
            if not keys:
                continue
            open_q = self.db.q(f"SELECT 1 FROM questions WHERE answered=0 AND key IN ({','.join('?' * len(keys))})", keys)
            if not open_q:
                self.db.update_job(j["id"], status="queued", detail="answers saved, trying again", waiting_on=None)
                self.db.timeline(j["id"], "Your answers were saved · back in line")

    # ------------------------------------------------------------------ discovery
    def find_companies(self):
        """AI suggests employers for this resume; Flare checks which ones have a public job board."""
        if self.discovery["running"]:
            return
        self.discovery.update(running=True, note="Reading your resume…", found=0)
        self.changed()
        try:
            s, prof = get_settings(self.db), get_profile(self.db)
            ai = AI(s.get("ai_key"), s.get("ai_model"))
            titles = (s.get("titles") or prof.get("titles") or [])[:6]
            if not ai.enabled:
                self.discovery["note"] = "Finding employers needs an AI key (Settings). You can still add companies by link."
                return
            self.discovery["note"] = "Asking AI for employers that hire for your roles…"
            self.changed()
            data = ai.suggest_employers(profile_text(prof), titles, s.get("locations", []), s.get("remote_ok"))
            if data.get("titles") and not s.get("titles"):
                from .settings import save_settings
                save_settings(self.db, {"titles": [t for t in data["titles"] if isinstance(t, str)][:8]})
            emps = [e for e in data.get("employers", []) if isinstance(e, dict) and e.get("name")][:40]
            found = 0
            for i, e in enumerate(emps):
                self.discovery["note"] = f"Checking {e['name']} ({i + 1}/{len(emps)})"
                self.changed()
                c = self.add_company_by_link(e["url"]) if e.get("url") else None
                if not c:
                    c = self._probe(e["name"])
                if c:
                    found += 1
                    self.discovery["found"] = found
            self.discovery["note"] = f"Added {found} employers with public job boards. Checking them for jobs now."
            self.log("discover", f"Found {found} employers that match your resume")
            threading.Thread(target=self.watch_cycle, daemon=True).start()
        except Exception as e:
            self.discovery["note"] = f"Couldn't finish: {str(e)[:140]}"
        finally:
            self.discovery["running"] = False
            self.changed()

    def _probe(self, name):
        gh, lv = ADAPTERS["greenhouse"], ADAPTERS["lever"]
        want = set(re.findall(r"[a-z0-9]+", name.lower())) - {"inc", "llc", "the", "co", "corp", "group"}
        for slug in slugs(name):
            if gh.verify(slug):
                board = gh.board_name(slug) or ""
                got = set(re.findall(r"[a-z0-9]+", board.lower()))
                if want and got and not (want & got):
                    continue          # same slug, different organization
                return self._add_company(board or name, "greenhouse", slug, f"https://boards.greenhouse.io/{slug}")
            if lv.verify(slug):
                return self._add_company(name, "lever", slug, f"https://jobs.lever.co/{slug}")
        return None

    def _add_company(self, name, ats, token, url, watch=1):
        existing = self.db.one("SELECT * FROM companies WHERE ats=? AND token=?", (ats, token))
        if existing:
            return existing
        cid = self.db.x("INSERT INTO companies(name,ats,token,url,watch,created_at) VALUES(?,?,?,?,?,?)",
                        (name, ats, token, url, watch, time.time()))
        self.log("company", f"Watching {name} ({ADAPTERS[ats].label})")
        return self.db.one("SELECT * FROM companies WHERE id=?", (cid,))

    def add_company_by_link(self, url, name=None):
        d = detect(url)
        if d["ats"] in ("greenhouse", "lever", "workday", "icims"):
            ad = ADAPTERS[d["ats"]]
            if not ad.verify(d["token"]):
                return None
            nm = name or (ad.board_name(d["token"]) if d["ats"] == "greenhouse" else None) or company_name_from_token(d["token"])
            return self._add_company(nm, d["ats"], d["token"], url)
        return None

    def add_job_link(self, url):
        """Queue one specific posting you picked yourself (any site)."""
        d = detect(url)
        if d["ats"] in ("greenhouse", "lever", "workday", "icims") and d["job_id"]:
            c = self.add_company_by_link(url)
            if c:
                for j in ADAPTERS[d["ats"]].discover(c, [], limit=500):
                    if j["ext_id"].endswith(":" + str(d["job_id"])) or str(d["job_id"]) in (j.get("url") or ""):
                        jid = self.db.add_job(j) or self.db.one("SELECT id FROM jobs WHERE source=? AND ext_id=?", (j["source"], j["ext_id"]))["id"]
                        self.db.update_job(jid, status="queued", approved=1, detail="added by you")
                        self.db.timeline(jid, "Added by you · queued")
                        self.changed()
                        return jid
        src = "linkedin" if d["ats"] == "linkedin" else "generic"
        ext = d["job_id"] if src == "linkedin" and d["job_id"] else url
        job = {"source": src, "ext_id": ext, "company": company_name_from_token(d["token"]) if src == "generic" else "",
               "title": "(job you added)", "url": url if src == "generic" else f"https://www.linkedin.com/jobs/view/{ext}/",
               "apply_url": url, "status": "queued"}
        jid = self.db.add_job(job)
        if jid:
            self.db.update_job(jid, approved=1, detail="added by you")
            self.db.timeline(jid, "Added by you · queued")
        self.changed()
        return jid

    # ------------------------------------------------------------------ accounts (Workday etc.)
    def account_for(self, host):
        prof = get_profile(self.db)
        email = prof["contact"].get("email") or ""
        row = self.db.one("SELECT * FROM accounts WHERE host=?", (host,))
        if row:
            return row["email"], row["password"], False
        alphabet = string.ascii_letters + string.digits
        pw = "".join(secrets.choice(alphabet) for _ in range(14)) + secrets.choice("!@#$%") + secrets.choice(string.digits) + "Aa"
        self.db.x("INSERT INTO accounts(host,email,password,created_at) VALUES(?,?,?,?)", (host, email, pw, time.time()))
        return email, pw, True

    # ------------------------------------------------------------------ bots
    def _bot(self, n):
        pw = browser = signed_ctx = None
        last_board = ""
        try:
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start()
            while not self.stop_evt.is_set() and n not in self.retire:
                s = get_settings(self.db)
                if self.paused:
                    self._w(n, state="paused", step="Paused", pct=0, job_id=None, company="", title="")
                    if signed_ctx and last_board != "paused":
                        self._board(signed_ctx, n, "Paused", "Press Continue in Flare to keep going."); last_board = "paused"
                    self._sleep(2, n)
                    continue
                if self.db.applied_today() >= int(s.get("daily_cap", 40)):
                    self._w(n, state="capped", step="Daily cap reached · resumes tomorrow", pct=0, job_id=None, company="", title="")
                    if signed_ctx and last_board != "capped":
                        self._board(signed_ctx, n, "Done for today", "The daily limit was reached. Flare starts again tomorrow."); last_board = "capped"
                    self._sleep(30, n)
                    continue
                blocked = [src for src, until in self.blocked_until.items() if until > time.time()]
                li_ok = n == 1 and s.get("linkedin_enabled") and "linkedin" not in blocked and not self.li_skip
                if self.li_skip and signed_ctx:       # not using LinkedIn after all: don't leave its window sitting there
                    try:
                        signed_ctx.close()
                    except Exception:
                        pass
                    signed_ctx = None
                jid = self._claim(n, li_ok, blocked)
                if not jid:
                    if li_ok and time.time() - self.scout["last"] > self.SCOUT_EVERY:
                        signed_ctx = signed_ctx or self._signed_in(pw, s)
                        self._scout(n, signed_ctx, s)
                        continue
                    self._w(n, state="idle", step="Waiting for matching jobs", pct=0, job_id=None, company="", title="", ats="")
                    if signed_ctx and last_board != "idle" and not self.li_skip:
                        mins = max(1, int((self.scout["last"] + self.SCOUT_EVERY - time.time()) / 60))
                        self._board(signed_ctx, n, "Waiting for new jobs",
                                    f"Every job found so far is done or waiting on you. Flare searches LinkedIn again in about {mins} minutes.")
                        last_board = "idle"
                    self._sleep(8, n)
                    continue
                job = self.db.job(jid)
                ad = adapter(job["source"])
                last_board = ""
                try:
                    if ad.needs_signed_in_browser:
                        signed_ctx = signed_ctx or self._signed_in(pw, s)
                        outcome = self._process(n, job, ad, signed_ctx, own_context=False)
                    else:
                        if browser is None or not browser.is_connected():
                            browser = launch_browser(pw, headless=not s.get("show_browsers", True))
                        ctx = prep(browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-US"))
                        try:
                            outcome = self._process(n, job, ad, ctx, own_context=True)
                        finally:
                            try:
                                ctx.close()
                            except Exception:
                                pass
                except Exception as e:
                    where = traceback.extract_tb(e.__traceback__)[-1]
                    msg = f"{type(e).__name__}: {str(e)[:160]} ({where.name}:{where.lineno})"
                    self.db.update_job(jid, status="error", detail=msg, worker=None)
                    self.db.timeline(jid, "Error: " + msg, "error")
                    self.log("error", f"Error on {job.get('company') or 'a job'}: {str(e)[:90]}", jid)
                    outcome = "error"
                    if "closed" in str(e).lower() or "disconnected" in str(e).lower():
                        browser = None
                        signed_ctx = None
                wait = 0
                if outcome in ("applied", "practice"):
                    lo, hi = int(s.get("delay_min", 45)), int(s.get("delay_max", 120))
                    wait = random.uniform(min(lo, hi), max(lo, hi))
                if signed_ctx and ad.needs_signed_in_browser:
                    where = f"{job.get('company') or 'a company'} · {(job.get('title') or '')[:60]}"
                    head, sub = {
                        "applied": ("Application sent", where),
                        "practice": ("Practice run done (not sent)", where),
                        "question": ("This one needs your answer", f"{where}. Answer it in Flare under Questions. Flare finishes it on the next scan (or right away if a scan is running)."),
                        "review": ("Waiting for you to check the resume", where),
                        "verify": ("This one needs you", f"{where}. Check your email."),
                        "skip": ("Skipped: not a good fit", where),
                        "signin": ("LinkedIn was skipped", "It isn't signed in. Flare asks again on the next scan."),
                        "blocked": ("LinkedIn asked if you're human", "Flare never tries to get past that. It will try LinkedIn again later."),
                    }.get(outcome, ("Couldn't finish that one", f"{where}. Moving on to the next job."))
                    self._board(signed_ctx, n, head, sub, wait or None)
                    last_board = "job"
                if wait:
                    self._w(n, state="cooldown", step=f"Pausing {int(wait)}s like a person would", pct=100)
                    self._sleep(wait, n)
        except Exception as e:
            self._w(n, state="error", step=f"Bot stopped: {str(e)[:120]}")
            self.log("error", f"Bot {n} stopped: {str(e)[:120]}")
            time.sleep(1)
        finally:
            for obj in (signed_ctx, browser):
                try:
                    if obj:
                        obj.close()
                except Exception:
                    pass
            try:
                if pw:
                    pw.stop()
            except Exception:
                pass
            with self.lock:
                self.workers.pop(n, None)
                self.retire.discard(n)
            self.changed()

    SCOUT_EVERY = 30 * 60      # search LinkedIn again this often when there's nothing left to apply to

    def _claim(self, n, linkedin_ok, blocked):
        with self.db.lock:
            cond = ["status='queued'"]
            if not linkedin_ok:
                cond.append("source!='linkedin'")
            if blocked:
                cond.append(f"source NOT IN ({','.join('?' * len(blocked))})")
            r = self.db.c.execute(f"SELECT id FROM jobs WHERE {' AND '.join(cond)} "
                                  "ORDER BY approved DESC, COALESCE(score,50) DESC, found_at ASC LIMIT 1", blocked).fetchone()
            if not r:
                return None
            self.db.c.execute("UPDATE jobs SET status='applying', worker=?, attempts=attempts+1, updated_at=? WHERE id=?",
                              (n, time.time(), r["id"]))
            self.db.c.commit()
            return r["id"]

    def _signed_in(self, pw, s):
        ctx = launch_profile(pw, paths.browser_profile("main"), headless=False)
        pages = list(ctx.pages)
        for p in pages[1:]:          # old tabs Chrome brought back: close them so only the bot's tab is left
            try:
                p.close()
            except Exception:
                pass
        try:
            (pages[0] if pages else ctx.new_page()).goto("about:blank")
        except Exception:
            pass
        return ctx

    @staticmethod
    def _page(ctx, own_context):
        """A page to work in. A signed-in browser already has one open: use it, don't leave it sitting blank."""
        if not own_context:
            for p in ctx.pages:
                try:
                    if not p.is_closed() and (p.url in ("about:blank", "", "chrome://newtab/") or "linkedin.com" in p.url):
                        try:
                            p.bring_to_front()
                        except Exception:
                            pass
                        return p, False
                except Exception:
                    continue
        return ctx.new_page(), True

    def _done(self, page, close):
        try:
            if close:
                page.close()
            else:
                self._board_on(page, "Finishing up", "Saving what happened with that job.")
        except Exception:
            pass

    # ------------------------------------------------------------------ the signed-in bot window between jobs
    BOARD = """<!doctype html><html><head><meta charset="utf-8"><title>Flare · Bot {n}</title><style>
      html,body{{margin:0;height:100%;font-family:'Segoe UI',system-ui,sans-serif;background:#FAFAF9;color:#211F1D}}
      .w{{height:100%;display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box}}
      .c{{background:#fff;border:1px solid #E4E4DE;border-top:4px solid #F97316;border-radius:14px;padding:36px 40px;max-width:560px;width:100%}}
      .t{{color:#5B6470;font-size:15px;margin-bottom:10px}} h1{{font-size:26px;margin:0 0 10px;font-weight:650}}
      p{{font-size:17px;color:#5B6470;margin:0 0 6px;line-height:1.5}} b#s{{color:#1F2328}}
      </style></head><body><div class="w"><div class="c"><div class="t">Flare · Bot {n} · LinkedIn</div>
      <h1>{head}</h1><p>{sub}</p>{timer}<p style="font-size:14px;margin-top:18px">You can leave this window alone. Don't close it while Flare is running.</p></div></div>
      {script}</body></html>"""

    def _board_on(self, page, head, sub, seconds=None):
        from html import escape
        timer = script = ""
        if seconds:
            timer = f'<p>Taking a short break, like a person would. Next job in <b id="s">{int(seconds)}</b> seconds.</p>'
            script = ("<script>let s=%d;const e=document.getElementById('s');"
                      "setInterval(()=>{if(s>0){s--;e.textContent=s;}},1000)</script>" % int(seconds))
        if not page.url.startswith("about:"):
            # LinkedIn's page security blocks writing into it and would leave it white: leave it first
            page.goto("about:blank")
        page.set_content(self.BOARD.format(n=self._bot_n(page), head=escape(head), sub=escape(sub), timer=timer, script=script))

    def _bot_n(self, page):
        return getattr(page, "_flare_bot", 1)

    def _board(self, ctx, n, head, sub, seconds=None):
        """Show what the bot is doing in its LinkedIn window instead of leaving a blank page."""
        if not ctx:
            return
        try:
            page, _ = self._page(ctx, False)
            page._flare_bot = n
            self._board_on(page, head, sub, seconds)
        except Exception:
            pass

    def _scout(self, n, ctx, s):
        self.scout["last"] = time.time()
        prof = get_profile(self.db)
        titles = (s.get("titles") or prof.get("titles") or [])[:5]
        if not titles:
            self.scout["note"] = "No target titles yet"
            self.scan["scout_done"] = True       # nothing to search for: don't keep the scan waiting
            return
        self._w(n, state="working", step="Searching LinkedIn for Easy Apply jobs", pct=10, company="LinkedIn", title="Search", ats="linkedin")
        page, close = self._page(ctx, False)
        self.scan["scout_done"] = False
        try:
            look = lambda: ADAPTERS["linkedin"].scout(page, titles, s.get("locations", []), s.get("remote_ok"))
            try:
                found = look()
            except SignInNeeded:
                if not self._ask_signin(n, page):
                    return
                self._w(n, state="working", step="Searching LinkedIn for Easy Apply jobs", pct=10, company="LinkedIn", title="Search", ats="linkedin")
                found = look()
            new = 0
            for j in found:
                j["status"] = "queued"
                if self.db.add_job(j):
                    new += 1
            self.scout["note"] = f"{new} new LinkedIn jobs"
            if new:
                self.log("watch", f"LinkedIn search found {new} new Easy Apply jobs")
        except Exception as e:
            self.scout["note"] = str(e)[:140]
            self.log("error", f"LinkedIn search: {str(e)[:120]}")
        finally:
            self.scan["scout_done"] = True
            self._done(page, close)

    def _process(self, n, job, ad, ctx, own_context):
        jid = job["id"]
        s, prof = get_settings(self.db), get_profile(self.db)
        ai = AI(s.get("ai_key"), s.get("ai_model"))
        self._w(n, state="working", job_id=jid, company=job["company"] or ad.label, title=job["title"],
                ats=ad.label, step="Opening", pct=3, since=time.time())
        page, close = self._page(ctx, own_context)
        try:
            # LinkedIn and pasted links: read the posting first, then judge it
            if hasattr(ad, "prepare") and job["source"] == "linkedin":
                self._w(n, step="Reading the posting", pct=6)
                fields, why = ad.prepare(page, job)
                if why == "SIGNIN" and self._ask_signin(n, page):
                    self._w(n, state="working", step="Reading the posting", pct=6, company=job["company"] or ad.label, title=job["title"])
                    fields, why = ad.prepare(page, job)
                if fields:
                    self.db.update_job(jid, **fields)
                    job.update(fields)
                    self._w(n, company=job["company"], title=job["title"])
                if why == "SIGNIN":
                    # not signed in: keep the job for the next scan and leave LinkedIn on
                    self.db.update_job(jid, status="queued", worker=None)
                    self.li_skip = self.li_skip or "LinkedIn was skipped because it isn't signed in"
                    return "signin"
                if why == "BLOCKED":
                    return self._blocked(jid, "linkedin", "LinkedIn showed a human-verification check")
                if why:
                    self.db.update_job(jid, status="skipped", detail=why, worker=None)
                    return "skip"
            if not job.get("approved") and job["source"] == "linkedin":
                ev = evaluate(job, prof, s, ai)
                self.db.update_job(jid, score=ev["score"], chance=ev["chance"], reasons=ev["reasons"],
                                   pay_lo=job.get("pay_lo"), pay_hi=job.get("pay_hi"))
                if ev["blocker"] or ev["score"] < int(s.get("min_score", 55)):
                    self.db.update_job(jid, status="skipped", worker=None,
                                       detail=ev["blocker"] or f"fit {ev['score']} is under your minimum")
                    self.log("skip", f"Skipped {job['title'][:50]} — {(ev['blocker'] or 'fit ' + str(ev['score']))[:60]}", jid)
                    return "skip"

            # tailored resume
            resume_path, notes = self._resume_for(n, job, prof, s, ai)
            if s.get("review_resume") and not job.get("approved"):
                self.db.update_job(jid, status="review", worker=None, detail="Waiting for you to approve the tailored resume")
                self.log("review", f"Resume ready for review: {job['company']} · {job['title'][:50]}", jid)
                self.attention("review", f"{job.get('company') or 'A company'} · {job.get('title', '')[:60]}")
                return "review"

            memory = {r["key"]: r["value"] for r in self.db.q("SELECT key, value FROM answers")}
            answerer = Answerer(prof, s, memory, ai)
            shot = paths.shots() / f"{jid}.png"
            actx = ApplyContext(answerer, resume_path, bool(s.get("practice_mode", True)),
                                lambda t: self.db.timeline(jid, t), shot, paths.debug() / str(jid),
                                self.account_for, prof, s)
            actx.step_cb = lambda pct, text: self._w(n, pct=max(10, min(97, pct)), step=text)
            job["platform_name"] = "Company website" if job["source"] != "linkedin" else "LinkedIn"
            res = ad.apply(page, job, actx)
            for q, a in answerer.used_ai:
                self.db.timeline(jid, f"AI wrote an answer for “{q[:60]}”")
            return self._result(n, job, res, actx, shot)
        finally:
            self._done(page, close)

    def _resume_for(self, n, job, prof, s, ai):
        jid = job["id"]
        name = "_".join(x for x in (prof["contact"].get("first_name"), prof["contact"].get("last_name")) if x) or "Resume"
        out_dir = paths.tailored() / str(jid)
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{name}_Resume.pdf"
        existing = self.db.job(jid)
        if existing.get("resume_pdf") and (out_dir / out.name).exists():
            return out, existing.get("changes") or []
        if s.get("tailor", True) and prof.get("experience"):
            self._w(n, step="Tailoring your resume", pct=8)
            t, notes, how = tailor_mod.tailor(prof, job, ai)
            render.render_pdf(t, s.get("template", "ats"), out)
            self.db.update_job(jid, resume_pdf=str(out), changes=notes)
            self.db.timeline(jid, "Resume tailored" + (f" · {len(notes)} change{'s' if len(notes) != 1 else ''}" if notes else ""))
            return out, notes
        if prof.get("experience"):
            render.render_pdf(prof, s.get("template", "ats"), out)
            self.db.update_job(jid, resume_pdf=str(out))
            return out, []
        return self.db.get("resume_file"), []

    def _blocked(self, jid, source, why):
        until = (datetime.now() + timedelta(hours=12)).timestamp()
        self.blocked_until[source] = until
        if source == "linkedin":
            self.scan["scout_done"] = True
        self.db.update_job(jid, status="queued", worker=None, detail=why + " · will retry later")
        self.log("blocked", f"{why}. Paused {ADAPTERS.get(source, ADAPTERS['generic']).label} jobs for 12 hours.", jid)
        if get_settings(self.db).get("stop_on_check") and source == "linkedin":
            from .settings import save_settings
            save_settings(self.db, {"linkedin_enabled": False})
        return "blocked"

    def _result(self, n, job, res, actx, shot):
        jid = job["id"]
        label = f"{job.get('company') or 'a company'} · {job.get('title', '')[:60]}"
        st = res.status
        if st == "submitted":
            self.db.update_job(jid, status="applied", applied_at=time.time(), detail=res.detail or "",
                               screenshot=str(shot) if shot.exists() else None, worker=None)
            self.db.timeline(jid, "Submitted" + (f" · {res.detail}" if res.detail else ""), "done")
            self.log("applied", f"Applied — {label}", jid)
            self._w(n, pct=100, step="Submitted")
            return "applied"
        if st == "practice":
            self.db.update_job(jid, status="practiced", detail=res.detail, screenshot=str(shot) if shot.exists() else None, worker=None)
            self.db.timeline(jid, "Practice run: every field filled, Submit not pressed", "done")
            self.log("practice", f"Practice run — {label} (not submitted)", jid)
            self._w(n, pct=100, step="Practice run complete")
            return "practice"
        if st == "unanswered":
            keys = []
            for q in res.questions:
                k = qkey(q["label"])
                if not k:
                    continue
                keys.append(k)
                ex = self.db.one("SELECT * FROM questions WHERE key=?", (k,))
                if ex:
                    self.db.x("UPDATE questions SET answered=0, options=?, kind=?, job_id=?, company=? WHERE key=?",
                              (json.dumps(q.get("options") or []), q.get("kind"), jid, job.get("company"), k))
                else:
                    self.db.x("INSERT INTO questions(key,text,kind,options,job_id,company,created_at) VALUES(?,?,?,?,?,?,?)",
                              (k, q["label"][:400], q.get("kind"), json.dumps(q.get("options") or []), jid, job.get("company"), time.time()))
            self.db.update_job(jid, status="needs_answer", waiting_on=json.dumps(keys), worker=None,
                               detail="; ".join(q["label"][:80] for q in res.questions)[:300])
            self.db.timeline(jid, f"Needs your answer: {res.questions[0]['label'][:80] if res.questions else ''}", "wait")
            self.log("question", f"Needs answer — {job.get('company') or 'job'}: “{res.questions[0]['label'][:70] if res.questions else ''}”", jid)
            if res.questions:
                self.attention("question", f"{job.get('company') or 'A company'} asked: “{res.questions[0]['label'][:90].rstrip('* ')}”")
            return "question"
        if st == "verify":
            self.db.update_job(jid, status="needs_action", detail=res.detail, worker=None)
            self.db.timeline(jid, res.detail, "wait")
            self.log("action", f"Action needed — {label}: check your email", jid)
            self.attention("action", f"{job.get('company') or 'A company'}: check your email and click the link they sent")
            return "verify"
        if st == "blocked":
            return self._blocked(jid, job["source"], f"{ADAPTERS.get(job['source'], ADAPTERS['generic']).label} asked for a human check")
        self.db.update_job(jid, status="error", detail=res.detail or st, worker=None)
        self.db.timeline(jid, f"Stopped: {res.detail or st}", "error")
        self.log("error", f"Couldn't finish — {label}: {(res.detail or st)[:80]}", jid)
        return "error"

    # ------------------------------------------------------------------ LinkedIn sign-in window
    SIGNIN_WAIT = 30 * 60      # how long a scan leaves the window open for the person to sign in

    def _wait_signin(self, page, secs, cancelled):
        """Leave LinkedIn's sign-in page alone until the person is signed in (password, code and all).
        Returns "ok", "closed", "skipped" or "timeout". Never closes the window and never types in it."""
        li, ctx, end = ADAPTERS["linkedin"], page.context, time.time() + secs
        self.signin_show.clear()
        while time.time() < end:
            if cancelled():
                return "skipped"
            tabs = [p for p in ctx.pages if not p.is_closed()]
            if not tabs:
                return "closed"
            try:
                if any(p.url.startswith(li.BASE) and li.logged_in(p) for p in tabs):
                    self.db.set("linkedin_signed_in", time.time())
                    return "ok"
                if self.signin_show.is_set():
                    self.signin_show.clear()
                    tabs[-1].bring_to_front()
                tabs[0].wait_for_timeout(700)      # (not time.sleep: the browser's news only arrives while waiting on it)
            except Exception:
                time.sleep(0.5)                    # mid-navigation, or that tab just closed: look again
        return "timeout"

    def _ask_signin(self, n, page):
        """A scan ran into LinkedIn's sign-in page: tell the person and wait for them."""
        if self.li_skip:
            return False
        self._w(n, state="signin", step="Waiting for you to sign in to LinkedIn", pct=5, job_id=None, company="LinkedIn", title="Sign in", ats="linkedin")
        self.signin_skip.clear()
        self.log("action", "LinkedIn needs you to sign in. The window stays open until you do.")
        try:
            if page.locator('input[type="password"]').count() == 0 and "/checkpoint" not in page.url:
                page.goto(ADAPTERS["linkedin"].BASE + "/login", wait_until="domcontentloaded", timeout=45000)
            page.bring_to_front()
        except Exception:
            pass
        self.changed()
        self.attention("signin", "LinkedIn is asking for your password. Sign in to the window Flare opened and the scan keeps going by itself.")
        got = self._wait_signin(page, self.SIGNIN_WAIT, lambda: self.stop_evt.is_set() or self.signin_skip.is_set() or n in self.retire)
        if got == "ok":
            self.log("system", "Signed in to LinkedIn. Continuing the scan.")
            self.changed()
            return True
        self.li_skip = {"closed": "LinkedIn was skipped because its sign-in window was closed",
                        "timeout": "LinkedIn was skipped because nobody signed in"}.get(got, "LinkedIn was skipped this time")
        if not self.stop_evt.is_set():
            self.log("skip", self.li_skip)
        self.changed()
        return False

    def open_linkedin_signin(self):
        if self.running:
            raise RuntimeError("Stop the bots first, then sign in.")
        if self.linkedin_window:
            self.signin_show.set()
            return
        if not self._wait_closed(45):
            raise RuntimeError("Flare is still closing the last scan's browser windows. Try again in a few seconds.")
        self.linkedin_window = "open"
        self.changed()

        def run():
            from playwright.sync_api import sync_playwright
            try:
                with sync_playwright() as p:
                    ctx = self._signed_in(p, None)
                    page = ctx.pages[0]
                    page.goto(ADAPTERS["linkedin"].BASE + "/login")
                    page.bring_to_front()
                    if self._wait_signin(page, self.SIGNIN_WAIT, lambda: False) == "ok":
                        self.log("system", "LinkedIn sign-in saved")
                        try:
                            page.wait_for_timeout(1500)      # let LinkedIn finish saving the sign-in
                        except Exception:
                            pass
                    try:
                        ctx.close()
                    except Exception:
                        pass
            except Exception as e:
                self.log("error", f"LinkedIn sign-in window: {str(e)[:120]}")
            finally:
                self.linkedin_window = None
                self.changed()
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ snapshot
    def snapshot(self):
        s = get_settings(self.db)
        c = self.db.counts()
        with self.lock:
            ws = [dict(w) for _, w in sorted(self.workers.items())]
        return {
            "running": self.running, "paused": self.paused, "practice": bool(s.get("practice_mode", True)),
            "bots": int(s.get("bots", 2)), "workers": ws,
            "counts": {
                "applied_today": self.db.applied_today(), "cap": int(s.get("daily_cap", 40)),
                "queued": c.get("queued", 0) + c.get("applying", 0), "applied": c.get("applied", 0),
                "practiced": c.get("practiced", 0), "skipped": c.get("skipped", 0),
                "needs_answer": self.db.one("SELECT COUNT(*) n FROM questions WHERE answered=0")["n"],
                "review": c.get("review", 0), "errors": c.get("error", 0), "needs_action": c.get("needs_action", 0),
                "new": c.get("new", 0),
            },
            "per_day": self.db.per_day(7),
            "watch": dict(self.watch), "discovery": dict(self.discovery), "scout": dict(self.scout),
            "blocked": {k: v for k, v in self.blocked_until.items() if v > time.time()},
            "companies": self.db.one("SELECT COUNT(*) n FROM companies")["n"],
            "linkedin": {"enabled": bool(s.get("linkedin_enabled")), "signed_in": bool(self.db.get("linkedin_signed_in")),
                         "window": self.linkedin_window},
            "setup_done": bool(s.get("setup_done")), "ai": bool(s.get("ai_key")),
            "has_resume": bool(self.db.get("resume_file")),
            "stopping": self.stopping or any(t.is_alive() for t in self.closing),
            "scan": {k: v for k, v in self.scan.items() if k != "keep"}, "last_scan": self.db.get("last_scan"),
        }
