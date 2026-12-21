"""Local web server for the dashboard. Listens on 127.0.0.1 only, and every API call
must carry this session's secret token, so other websites can't drive it."""
import json
import mimetypes
import re
import secrets
import shutil
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, paths, system
from .adapters.detect import ADAPTERS, detect
from .ai import AI
from .answers import qkey
from .resume import parse as rparse, render
from .settings import DEFAULTS, TEMPLATES, profile, save_profile, save_settings, settings

WEB = Path(__file__).resolve().parent / "web"
JOB_COLS = "id, source, company, title, location, url, score, chance, status, detail, applied_at, found_at, updated_at, pay_lo, pay_hi, worker, approved"
SAFE_SETTINGS = set(DEFAULTS) - {"ai_key"}


class App:
    def __init__(self, db, engine, bus):
        self.db, self.engine, self.bus = db, engine, bus
        self.token = secrets.token_urlsafe(24)


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Flare"

        def log_message(self, *a):
            pass

        # ---------------------------------------------------------- helpers
        def send(self, code, body, ctype="application/json", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, default=str).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def ok(self, data=None):
            self.send(200, data if data is not None else {"ok": True})

        def err(self, code, msg):
            self.send(code, {"error": msg})

        def body_json(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                raise ValueError("request too large")
            raw = self.rfile.read(n) if n else b""
            return json.loads(raw or b"{}")

        def authed(self, qs):
            tok = self.headers.get("X-Flare-Token") or (qs.get("t") or [""])[0]
            return secrets.compare_digest(tok, app.token)

        # ---------------------------------------------------------- routing
        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def do_PUT(self):
            self.route("PUT")

        def do_DELETE(self):
            self.route("DELETE")

        def route(self, method):
            u = urlparse(self.path)
            qs = parse_qs(u.query)
            p = u.path
            try:
                host = (self.headers.get("Host") or "").split(":")[0]
                if host not in ("127.0.0.1", "localhost"):
                    return self.err(403, "local only")
                if method == "GET" and p == "/ping":
                    return self.send(200, {"app": "jobops", "version": __version__})
                if method == "GET" and (p == "/" or p == "/index.html"):
                    html = (WEB / "index.html").read_text(encoding="utf8").replace("__TOKEN__", app.token).replace("__VERSION__", __version__)
                    return self.send(200, html, "text/html; charset=utf-8",
                                     {"Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-src 'self' blob:; object-src 'self' blob:; script-src 'self'; connect-src 'self'"})
                if method == "GET" and p.startswith("/static/"):
                    f = (WEB / p[len("/static/"):]).resolve()
                    if WEB not in f.parents or not f.is_file():
                        return self.err(404, "not found")
                    ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
                    if f.suffix == ".js":
                        ctype = "text/javascript; charset=utf-8"
                    return self.send(200, f.read_bytes(), ctype)
                if not p.startswith("/api/"):
                    return self.err(404, "not found")
                if not self.authed(qs):
                    return self.err(401, "bad token")
                name = f"{method} {re.sub(r'/[0-9]+(?=/|$)', '/:id', p)}"
                fn = ROUTES.get(name)
                if not fn:
                    return self.err(404, f"no route {name}")
                ids = [int(x) for x in re.findall(r"/([0-9]+)(?=/|$)", p)]
                return fn(self, qs, *ids)
            except BrokenPipeError:
                pass
            except Exception as e:
                traceback.print_exc()
                try:
                    self.err(500, f"{type(e).__name__}: {e}")
                except Exception:
                    pass

        # ---------------------------------------------------------- state & stream
        def state(self, qs):
            snap = app.engine.snapshot()
            snap["version"] = __version__
            self.ok(snap)

        def stream(self, qs):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            seq = app.bus.seq
            last_state = 0.0
            pops = qs.get("n", ["0"])[0] == "1"      # this window shows its own pop-ups
            sid = secrets.token_hex(8)
            if pops:
                app.engine.pop_streams.add(sid)
            app.engine.streams.add(sid)
            try:
                self.wfile.write(f"event: hello\ndata: {json.dumps({'sid': sid})}\n\n".encode())
                self.wfile.write(f"event: state\ndata: {json.dumps(app.engine.snapshot(), default=str)}\n\n".encode())
                self.wfile.flush()
                while True:
                    items, seq = app.bus.wait(seq, 5)
                    out = []
                    want_state = False
                    for _, kind, data in items:
                        if kind == "state":
                            want_state = True
                        else:
                            out.append(f"event: {kind}\ndata: {json.dumps(data, default=str)}\n\n")
                    if want_state or time.time() - last_state > 10:
                        if time.time() - last_state < 0.35:
                            time.sleep(0.35)
                        out.append(f"event: state\ndata: {json.dumps(app.engine.snapshot(), default=str)}\n\n")
                        last_state = time.time()
                    if not out:
                        out.append(": ping\n\n")
                    self.wfile.write("".join(out).encode())
                    self.wfile.flush()
            except Exception:
                return
            finally:
                app.engine.pop_streams.discard(sid)
                app.engine.streams.discard(sid)

        def events(self, qs):
            self.ok(app.db.q("SELECT * FROM events ORDER BY ts DESC, id DESC LIMIT 60"))

        # ---------------------------------------------------------- engine
        def engine_action(self, qs):
            a = self.body_json().get("action")
            try:
                if a == "start":
                    app.engine.start()
                elif a == "pause":
                    app.engine.pause()
                elif a == "resume":
                    app.engine.resume()
                elif a == "stop":
                    threading.Thread(target=app.engine.stop, daemon=True).start()
                elif a == "watch":
                    app.db.set("last_watch", 0)
                    threading.Thread(target=app.engine.watch_cycle, daemon=True).start()
                elif a == "rescore":
                    threading.Thread(target=app.engine.score_new, daemon=True).start()
                else:
                    return self.err(400, "unknown action")
            except RuntimeError as e:
                return self.err(400, str(e))
            self.ok(app.engine.snapshot())

        # ---------------------------------------------------------- settings / profile
        def get_settings(self, qs):
            s = settings(app.db)
            key = s.pop("ai_key", "")
            s["ai_key_set"] = bool(key)
            s["ai_key_hint"] = ("…" + key[-4:]) if key else ""
            s["templates"] = TEMPLATES
            self.ok(s)

        def put_settings(self, qs):
            body = self.body_json()
            changes = {k: v for k, v in body.items() if k in SAFE_SETTINGS}
            if "ai_key" in body:
                changes["ai_key"] = (body["ai_key"] or "").strip()
            for k in ("bots", "daily_cap", "delay_min", "delay_max", "min_score", "salary_floor", "salary_ceiling",
                      "desired_salary", "watch_interval_min", "max_jobs_per_company"):
                if k in changes:
                    changes[k] = int(float(changes[k] or 0))
            if "bots" in changes:
                changes["bots"] = max(1, min(8, changes["bots"]))
            if "daily_cap" in changes:
                changes["daily_cap"] = max(1, min(200, changes["daily_cap"]))
            if "delay_min" in changes:
                changes["delay_min"] = max(10, changes["delay_min"])
            if "theme" in changes and changes["theme"] not in ("auto", "light", "dark"):
                changes["theme"] = "auto"
            save_settings(app.db, changes)
            if "bots" in changes:
                app.engine.set_bots(changes["bots"])
            app.engine.changed()
            self.get_settings(qs)

        def bye(self, qs):
            """The window is closing: from now on Flare shows Windows pop-ups itself."""
            sid = (qs.get("sid") or [""])[0]
            app.engine.pop_streams.discard(sid)
            app.engine.streams.discard(sid)
            self.ok()

        def notify_test(self, qs):
            from .notify import windows_toast
            ok = windows_toast("This is a test", "Flare will pop up like this when it needs you.", f"http://127.0.0.1:{app.engine.port}/#/settings")
            self.ok({"ok": ok})

        def test_ai(self, qs):
            key = self.body_json().get("ai_key") or settings(app.db).get("ai_key")
            try:
                ok = AI(key, settings(app.db).get("ai_model")).test()
                self.ok({"ok": ok})
            except Exception as e:
                self.ok({"ok": False, "error": str(e)[:200]})

        def get_profile(self, qs):
            self.ok(profile(app.db))

        def put_profile(self, qs):
            p = save_profile(app.db, self.body_json())
            self.ok(p)

        def get_system(self, qs):
            info = system.scan()
            info["data_folder"] = str(paths.home())
            self.ok(info)

        # ---------------------------------------------------------- resume
        def upload_resume(self, qs):
            name = unquote(self.headers.get("X-Filename") or "resume.pdf")
            ext = Path(name).suffix.lower()
            if ext not in (".pdf", ".docx", ".txt"):
                return self.err(400, "Use a PDF, Word (.docx) or text file.")
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n < 15_000_000:
                return self.err(400, "File is empty or larger than 15 MB.")
            data = self.rfile.read(n)
            d = paths.resumes()
            for old in d.glob("master.*"):
                old.unlink()
            dest = d / f"master{ext}"
            dest.write_bytes(data)
            s = settings(app.db)
            try:
                parsed, text, how = rparse.parse(dest, AI(s.get("ai_key"), s.get("ai_model")))
            except Exception as e:
                return self.err(400, str(e))
            app.db.set("resume_file", str(dest))
            app.db.set("resume_name", name)
            app.db.set("resume_text", text[:60000])
            current = profile(app.db)
            merged = dict(parsed)
            # keep answers the person already gave that a resume doesn't contain
            for k in ("work_authorized", "need_sponsorship", "relocate", "notice", "clearance", "eeo", "local_area", "cover_note"):
                merged[k] = current.get(k)
            contact = dict(current.get("contact", {}))
            contact.update({k: v for k, v in (parsed.get("contact") or {}).items() if v})
            merged["contact"] = contact
            p = save_profile(app.db, merged)
            if not s.get("titles") and p.get("titles"):
                save_settings(app.db, {"titles": p["titles"][:6]})
            if not s.get("locations") and contact.get("city"):
                save_settings(app.db, {"locations": [", ".join(x for x in (contact.get("city"), contact.get("state")) if x)]})
            app.engine.log("system", f"Read your resume ({'AI' if how == 'ai' else 'basic reader'}): {len(p.get('experience', []))} roles, {len(p.get('skills', []))} skills")
            self.ok({"profile": p, "method": how, "file": name})

        def resume_preview(self, qs):
            tpl = (qs.get("template") or [settings(app.db).get("template", "ats")])[0]
            if tpl not in TEMPLATES:
                tpl = "ats"
            sample = (qs.get("sample") or ["0"])[0] == "1"
            p = SAMPLE if sample else profile(app.db)
            out = paths.sub("previews") / f"{'sample' if sample else 'mine'}_{tpl}.pdf"
            render.render_pdf(p, tpl, out)
            self.send(200, out.read_bytes(), "application/pdf")

        def resume_info(self, qs):
            self.ok({"file": app.db.get("resume_name"), "has": bool(app.db.get("resume_file"))})

        # ---------------------------------------------------------- companies & discovery
        def companies(self, qs):
            rows = app.db.q("""SELECT c.*, (SELECT COUNT(*) FROM jobs j WHERE j.company_id=c.id AND j.status='applied') applied,
                               (SELECT COUNT(*) FROM jobs j WHERE j.company_id=c.id AND j.status IN ('queued','applying')) queued
                               FROM companies c ORDER BY c.created_at DESC""")
            for r in rows:
                r["ats_label"] = ADAPTERS.get(r["ats"]).label if r["ats"] in ADAPTERS else r["ats"]
            self.ok(rows)

        def add_company(self, qs):
            b = self.body_json()
            link = (b.get("url") or "").strip()
            if not link:
                return self.err(400, "Paste a careers page or job link.")
            d = detect(link)
            if d["ats"] in ("greenhouse", "lever", "workday", "icims") and not d.get("job_id"):
                c = app.engine.add_company_by_link(link, b.get("name"))
                if not c:
                    return self.err(400, f"Couldn't reach that {ADAPTERS[d['ats']].label} job board. Check the link.")
                threading.Thread(target=app.engine.watch_cycle, kwargs={"only_company": c["id"]}, daemon=True).start()
                return self.ok({"company": c})
            if d["ats"] in ("greenhouse", "lever", "workday", "icims", "linkedin", "generic"):
                if d["ats"] == "generic" and not re.search(r"job|career|position|opening|apply|posting|req", link, re.I):
                    return self.err(400, "That doesn't look like a job posting. Flare can watch Greenhouse, Lever, Workday and iCIMS career sites, or apply to a single job link.")
                jid = app.engine.add_job_link(link)
                return self.ok({"job_id": jid})
            return self.err(400, "Unrecognized link")

        def find_by_name(self, qs):
            name = (self.body_json().get("name") or "").strip()
            if not name:
                return self.err(400, "Type a company name")
            c = app.engine._probe(name)
            if not c:
                return self.err(404, f"Couldn't find a public Greenhouse or Lever board for {name}. Paste their careers page link instead (Workday and iCIMS work by link).")
            threading.Thread(target=app.engine.watch_cycle, kwargs={"only_company": c["id"]}, daemon=True).start()
            self.ok({"company": c})

        def update_company(self, qs, cid):
            b = self.body_json()
            if "watch" in b:
                app.db.x("UPDATE companies SET watch=? WHERE id=?", (1 if b["watch"] else 0, cid))
            if "name" in b and b["name"].strip():
                app.db.x("UPDATE companies SET name=? WHERE id=?", (b["name"].strip()[:120], cid))
            self.ok()

        def delete_company(self, qs, cid):
            app.db.x("UPDATE jobs SET status='skipped', detail='company removed' WHERE company_id=? AND status IN ('new','queued')", (cid,))
            app.db.x("DELETE FROM companies WHERE id=?", (cid,))
            app.engine.changed()
            self.ok()

        def check_company(self, qs, cid):
            threading.Thread(target=app.engine.watch_cycle, kwargs={"only_company": cid}, daemon=True).start()
            self.ok()

        def discover(self, qs):
            threading.Thread(target=app.engine.find_companies, daemon=True).start()
            self.ok()

        def discover_summary(self, qs):
            p, s = profile(app.db), settings(app.db)
            self.ok({"titles": s.get("titles") or p.get("titles"), "industries": p.get("industries", []),
                     "skills": p.get("skills", [])[:12], "years": p.get("total_years"), "education": p.get("highest_education"),
                     "locations": s.get("locations"), "remote_ok": s.get("remote_ok"),
                     "certifications": p.get("certifications", []), "exclude_words": s.get("exclude_words"),
                     "salary_floor": s.get("salary_floor"), "state": app.engine.discovery})

        # ---------------------------------------------------------- jobs
        def jobs(self, qs):
            st = (qs.get("status") or [""])[0]
            q = (qs.get("q") or [""])[0].strip()
            limit = min(500, int((qs.get("limit") or ["200"])[0]))
            where, args = [], []
            if st:
                sts = st.split(",")
                where.append(f"status IN ({','.join('?' * len(sts))})")
                args += sts
            if q:
                where.append("(title LIKE ? OR company LIKE ?)")
                args += [f"%{q}%", f"%{q}%"]
            sql = f"SELECT {JOB_COLS} FROM jobs {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY COALESCE(applied_at, updated_at, found_at) DESC LIMIT ?"
            self.ok(app.db.q(sql, args + [limit]))

        def job(self, qs, jid):
            j = app.db.job(jid)
            if not j:
                return self.err(404, "no such job")
            j["has_resume"] = bool(j.get("resume_pdf") and Path(j["resume_pdf"]).exists())
            j["has_shot"] = bool(j.get("screenshot") and Path(j["screenshot"]).exists())
            j["questions"] = app.db.q("SELECT * FROM questions WHERE job_id=? AND answered=0", (jid,))
            self.ok(j)

        def job_action(self, qs, jid):
            a = self.body_json().get("action")
            j = app.db.job(jid)
            if not j:
                return self.err(404, "no such job")
            if a in ("retry", "approve", "apply"):
                kw = {"status": "queued", "detail": "", "worker": None}
                if a in ("approve", "apply"):
                    kw["approved"] = 1
                app.db.update_job(jid, **kw)
                app.db.timeline(jid, {"retry": "Retry requested", "approve": "Resume approved by you", "apply": "You chose to apply anyway"}[a])
            elif a == "skip":
                app.db.update_job(jid, status="skipped", detail="skipped by you", worker=None)
            elif a == "interview":
                app.db.update_job(jid, status="interview")
                app.db.timeline(jid, "Marked: got an interview", "done")
            elif a == "retailor":
                if j.get("resume_pdf"):
                    try:
                        Path(j["resume_pdf"]).unlink()
                    except Exception:
                        pass
                app.db.update_job(jid, resume_pdf=None, changes=[], status="queued", approved=0)
            else:
                return self.err(400, "unknown action")
            app.engine.changed()
            self.ok(app.db.job(jid))

        def add_job(self, qs):
            url = (self.body_json().get("url") or "").strip()
            if not url.startswith("http"):
                return self.err(400, "Paste a full job link (starting with https://).")
            self.ok({"job_id": app.engine.add_job_link(url)})

        def job_file(self, qs, jid):
            kind = (qs.get("kind") or ["resume"])[0]
            j = app.db.job(jid)
            path = j and (j.get("resume_pdf") if kind == "resume" else j.get("screenshot"))
            if not path or not Path(path).exists():
                return self.err(404, "no file")
            f = Path(path).resolve()
            if paths.home().resolve() not in f.parents:
                return self.err(403, "outside data folder")
            ctype = "application/pdf" if f.suffix == ".pdf" else "image/png"
            disp = {"Content-Disposition": f'inline; filename="{f.name}"'}
            self.send(200, f.read_bytes(), ctype, disp)

        # ---------------------------------------------------------- questions & answers
        def questions(self, qs):
            rows = app.db.q("SELECT * FROM questions WHERE answered=0 ORDER BY created_at DESC")
            for r in rows:
                r["options"] = json.loads(r["options"] or "[]")
                r["waiting_jobs"] = app.db.one("SELECT COUNT(*) n FROM jobs WHERE status='needs_answer' AND waiting_on LIKE ?",
                                               (f'%"{r["key"]}"%',))["n"]
            self.ok(rows)

        def answer_question(self, qs, qid):
            b = self.body_json()
            q = app.db.one("SELECT * FROM questions WHERE id=?", (qid,))
            if not q:
                return self.err(404, "no such question")
            if b.get("skip"):
                app.db.x("UPDATE questions SET answered=1 WHERE id=?", (qid,))
                app.db.x("UPDATE jobs SET status='skipped', detail='you skipped a required question', waiting_on=NULL WHERE status='needs_answer' AND waiting_on LIKE ?",
                         (f'%"{q["key"]}"%',))
            else:
                val = b.get("value")
                if isinstance(val, list):
                    val = " | ".join(val)
                val = str(val or "").strip()
                if not val:
                    return self.err(400, "Type or pick an answer")
                app.db.x("INSERT INTO answers(key,text,value,updated_at) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                         (q["key"], q["text"], val, time.time()))
                app.db.x("UPDATE questions SET answered=1 WHERE id=?", (qid,))
            app.engine.requeue_answered()
            app.engine.changed()
            self.ok()

        def answers(self, qs):
            self.ok(app.db.q("SELECT * FROM answers ORDER BY updated_at DESC"))

        def put_answer(self, qs):
            b = self.body_json()
            text = (b.get("text") or "").strip()
            val = str(b.get("value") or "").strip()
            if not text or not val:
                return self.err(400, "Need a question and an answer")
            app.db.x("INSERT INTO answers(key,text,value,updated_at) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, text=excluded.text, updated_at=excluded.updated_at",
                     (qkey(b.get("key") or text), text, val, time.time()))
            self.ok()

        def delete_answer(self, qs):
            key = self.body_json().get("key")
            app.db.x("DELETE FROM answers WHERE key=?", (key,))
            self.ok()

        # ---------------------------------------------------------- accounts / linkedin
        def quit(self, qs):
            self.ok()

            def bye():
                app.engine.stop()
                app.engine._wait_closed(30)
                import os
                os._exit(0)
            threading.Timer(0.3, bye).start()

        def accounts(self, qs):
            self.ok(app.db.q("SELECT host, email, password, created_at FROM accounts ORDER BY created_at DESC"))

        def linkedin_signin(self, qs):
            try:
                app.engine.open_linkedin_signin()
            except RuntimeError as e:
                return self.err(400, str(e))
            self.ok()

        def linkedin_wait(self, qs):
            """While a scan waits for the LinkedIn sign-in: bring that window forward, or leave LinkedIn out this time."""
            e = app.engine
            (e.signin_skip if self.body_json().get("do") == "skip" else e.signin_show).set()
            self.ok()

        def reset_data(self, qs):
            what = self.body_json().get("what")
            if what == "factory":
                return self.ok(factory_reset(app))
            if app.engine.running:
                return self.err(400, "Stop the bots first.")
            if what == "history":
                app.db.x("DELETE FROM jobs")
                app.db.x("DELETE FROM events")
                app.db.x("DELETE FROM questions")
                for d in (paths.tailored(), paths.shots(), paths.debug()):
                    shutil.rmtree(d, ignore_errors=True)
            elif what == "everything":
                for t in ("jobs", "events", "questions", "answers", "companies", "accounts", "settings"):
                    app.db.x(f"DELETE FROM {t}")
                for d in (paths.tailored(), paths.shots(), paths.debug(), paths.resumes(), paths.sub("previews")):
                    shutil.rmtree(d, ignore_errors=True)
                shutil.rmtree(paths.sub("browser"), ignore_errors=True)
            else:
                return self.err(400, "unknown")
            app.engine.changed()
            self.ok()

    ROUTES = {
        "GET /api/state": H.state, "POST /api/notify/test": H.notify_test, "POST /api/bye": H.bye, "GET /api/stream": H.stream, "GET /api/events": H.events,
        "POST /api/engine": H.engine_action,
        "GET /api/settings": H.get_settings, "PUT /api/settings": H.put_settings, "POST /api/ai/test": H.test_ai,
        "GET /api/profile": H.get_profile, "PUT /api/profile": H.put_profile, "GET /api/system": H.get_system,
        "POST /api/resume": H.upload_resume, "GET /api/resume/preview": H.resume_preview, "GET /api/resume": H.resume_info,
        "GET /api/companies": H.companies, "POST /api/companies": H.add_company, "POST /api/companies/find": H.find_by_name,
        "PUT /api/companies/:id": H.update_company, "DELETE /api/companies/:id": H.delete_company,
        "POST /api/companies/:id/check": H.check_company,
        "POST /api/discover": H.discover, "GET /api/discover": H.discover_summary,
        "GET /api/jobs": H.jobs, "GET /api/jobs/:id": H.job, "POST /api/jobs/:id/action": H.job_action,
        "POST /api/jobs": H.add_job, "GET /api/jobs/:id/file": H.job_file,
        "GET /api/questions": H.questions, "POST /api/questions/:id": H.answer_question,
        "GET /api/answers": H.answers, "PUT /api/answers": H.put_answer, "DELETE /api/answers": H.delete_answer,
        "GET /api/accounts": H.accounts, "POST /api/linkedin/signin": H.linkedin_signin, "POST /api/linkedin/wait": H.linkedin_wait, "POST /api/reset": H.reset_data, "POST /api/quit": H.quit,
    }
    return H


def factory_reset(app):
    """Settings > Reset Flare: stop the bots and erase everything Flare saved, as if it was just installed.
    Resumes, tailored resumes, applications, answers, companies, saved logins, screenshots, stuck-form pages,
    the activity history and the log file. Deleted rows are overwritten in the database file, not just unlinked."""
    eng = app.engine
    eng.stop()
    db = app.db
    with db.lock:
        db.c.execute("PRAGMA secure_delete=ON")
        for t in ("jobs", "events", "questions", "answers", "companies", "accounts", "settings"):
            db.c.execute(f"DELETE FROM {t}")
        db.c.commit()
        db.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.c.execute("VACUUM")
    removed = []
    for name in ("resume", "tailored", "screenshots", "debug", "previews", "browser"):
        d = paths.home() / name
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
            removed.append(name)
    for f in paths.home().glob("*.log"):
        try:
            with open(f, "w", encoding="utf-8"):
                pass            # empty it (it may be open for writing right now)
        except OSError:
            pass
    eng.blocked_until.clear()
    eng._last_toast.clear()
    eng.changed()
    return {"ok": True, "removed": removed}


SAMPLE = {
    "contact": {"first_name": "Jordan", "last_name": "Sample", "email": "jordan@example.com", "phone": "6025550100",
                "city": "Phoenix", "state": "AZ"},
    "headline": "Operations Manager",
    "summary": "Operations manager with 6 years leading logistics and clinic teams. Known for tight schedules and lower costs.",
    "experience": [
        {"id": "e1", "title": "Operations Manager", "company": "Northwind Logistics", "location": "Phoenix, AZ",
         "start": "2021", "end": "Present", "bullets": [
             {"id": "e1b1", "text": "Led a team of 14 warehouse and dispatch staff across two shifts"},
             {"id": "e1b2", "text": "Cut overtime costs 18% by rebuilding the weekly schedule"},
             {"id": "e1b3", "text": "Managed vendor contracts worth $1.2M per year"}]},
        {"id": "e2", "title": "Clinic Operations Coordinator", "company": "Lakeshore Clinic", "location": "Tempe, AZ",
         "start": "2018", "end": "2021", "bullets": [
             {"id": "e2b1", "text": "Scheduled 40+ patient appointments per day for 5 providers"},
             {"id": "e2b2", "text": "Trained 6 new front-desk staff on the scheduling system"}]}],
    "education": [{"id": "d1", "degree": "B.S. Business Administration", "school": "Sample State University", "year": "2018"}],
    "skills": ["Team leadership", "Scheduling", "Budgeting", "Excel", "Vendor relations"],
    "certifications": ["OSHA 30"],
}


def serve(app, port=8765):
    handler = make_handler(app)
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), handler)
            srv.daemon_threads = True
            return srv, p
        except OSError:
            continue
    raise RuntimeError("No free port for the Flare window")
