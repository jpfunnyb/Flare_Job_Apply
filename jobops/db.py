"""SQLite storage. One connection shared by all threads behind a lock."""
import json
import sqlite3
import threading
import time
from datetime import datetime

from . import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY, name TEXT, ats TEXT, token TEXT, url TEXT,
  watch INTEGER DEFAULT 1, last_check REAL, status TEXT DEFAULT '', open_jobs INTEGER DEFAULT 0,
  created_at REAL, UNIQUE(ats, token));
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, source TEXT, ext_id TEXT, company TEXT, company_id INTEGER,
  title TEXT, location TEXT, url TEXT, apply_url TEXT, description TEXT,
  pay_lo INTEGER, pay_hi INTEGER, found_at REAL, score INTEGER, chance INTEGER, reasons TEXT,
  status TEXT DEFAULT 'new', detail TEXT DEFAULT '', resume_pdf TEXT, screenshot TEXT,
  changes TEXT, applied_at REAL, attempts INTEGER DEFAULT 0, worker INTEGER,
  waiting_on TEXT, approved INTEGER DEFAULT 0, timeline TEXT DEFAULT '[]', updated_at REAL,
  UNIQUE(source, ext_id));
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, text TEXT, kind TEXT, options TEXT,
  job_id INTEGER, company TEXT, created_at REAL, answered INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, text TEXT, value TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, text TEXT, job_id INTEGER);
CREATE TABLE IF NOT EXISTS accounts (host TEXT PRIMARY KEY, email TEXT, password TEXT, created_at REAL);
"""

ACTIVE = ("queued", "applying")


class DB:
    def __init__(self, path=None):
        self.path = str(path or paths.db_path())
        self.lock = threading.RLock()
        self.c = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self.c.row_factory = sqlite3.Row
        with self.lock:
            self.c.execute("PRAGMA journal_mode=WAL")
            self.c.executescript(SCHEMA)
            # a crash mid-application leaves jobs "applying": put them back in line
            self.c.execute("UPDATE jobs SET status='queued', worker=NULL WHERE status='applying'")
            self._fix_question_options()
            self.c.commit()

    def _fix_question_options(self):
        """Version 1.0.0 misread LinkedIn's new Yes/No questions: it saved "* Yes No" as the question and the
        question as every choice. Drop those entries (and any answer saved for them) and put their jobs back
        in line, so the bots read the questions again correctly."""
        bad = []
        for r in self.c.execute("SELECT key, options FROM questions").fetchall():
            try:
                opts = json.loads(r["options"] or "[]")
            except ValueError:
                continue
            if len(opts) >= 2 and len({(o or "").strip().lower() for o in opts}) == 1:
                bad.append(r["key"])
        if not bad:
            return
        for k in bad:
            self.c.execute("DELETE FROM questions WHERE key=?", (k,))
            self.c.execute("DELETE FROM answers WHERE key=?", (k,))
        for j in self.c.execute("SELECT id, waiting_on FROM jobs WHERE status='needs_answer'").fetchall():
            try:
                keys = json.loads(j["waiting_on"] or "[]")
            except ValueError:
                keys = []
            if any(k in bad for k in keys):
                self.c.execute("UPDATE jobs SET status='queued', waiting_on=NULL, detail='questions re-read after update' WHERE id=?", (j["id"],))

    # ------------------------------------------------------------------ basics
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql, args=()):
        with self.lock:
            cur = self.c.execute(sql, args)
            self.c.commit()
            return cur.lastrowid

    # ------------------------------------------------------------------ settings
    def get(self, key, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        if not r:
            return default
        try:
            return json.loads(r["value"])
        except Exception:
            return default

    def set(self, key, value):
        self.x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value)))

    # ------------------------------------------------------------------ jobs
    def add_job(self, job):
        """Insert a job if new. Returns its id, or None if already known."""
        cols = ["source", "ext_id", "company", "company_id", "title", "location", "url", "apply_url",
                "description", "pay_lo", "pay_hi"]
        vals = [job.get(c) for c in cols]
        with self.lock:
            try:
                cur = self.c.execute(
                    f"INSERT INTO jobs({','.join(cols)},found_at,updated_at,status) VALUES({','.join('?' * len(cols))},?,?,?)",
                    vals + [time.time(), time.time(), job.get("status", "new")])
                self.c.commit()
                return cur.lastrowid
            except sqlite3.IntegrityError:
                return None

    def job(self, jid):
        j = self.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if j:
            for k in ("reasons", "changes", "timeline"):
                try:
                    j[k] = json.loads(j[k]) if j[k] else []
                except Exception:
                    j[k] = []
        return j

    def update_job(self, jid, **kw):
        if not kw:
            return
        for k in ("reasons", "changes", "timeline"):
            if k in kw and not isinstance(kw[k], str):
                kw[k] = json.dumps(kw[k])
        kw["updated_at"] = time.time()
        sets = ",".join(f"{k}=?" for k in kw)
        self.x(f"UPDATE jobs SET {sets} WHERE id=?", list(kw.values()) + [jid])

    def timeline(self, jid, text, kind="info"):
        j = self.job(jid)
        if not j:
            return
        tl = j["timeline"] + [{"ts": time.time(), "text": text, "kind": kind}]
        self.update_job(jid, timeline=tl[-40:])

    def claim(self, worker, linkedin_ok):
        """Atomically take the best queued job for this worker."""
        with self.lock:
            where = "status='queued'" + ("" if linkedin_ok else " AND source!='linkedin'")
            r = self.c.execute(f"SELECT id FROM jobs WHERE {where} ORDER BY approved DESC, COALESCE(score,50) DESC, found_at ASC LIMIT 1").fetchone()
            if not r:
                return None
            self.c.execute("UPDATE jobs SET status='applying', worker=?, attempts=attempts+1, updated_at=? WHERE id=?",
                           (worker, time.time(), r["id"]))
            self.c.commit()
            return r["id"]

    def applied_today(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        r = self.one("SELECT COUNT(*) n FROM jobs WHERE status='applied' AND applied_at>=?", (start,))
        return r["n"] if r else 0

    def counts(self):
        rows = self.q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")
        return {r["status"]: r["n"] for r in rows}

    def per_day(self, days=7):
        out = []
        now = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(days - 1, -1, -1):
            d0 = now.timestamp() - i * 86400
            r = self.one("SELECT COUNT(*) n FROM jobs WHERE status='applied' AND applied_at>=? AND applied_at<?", (d0, d0 + 86400))
            out.append({"day": datetime.fromtimestamp(d0).strftime("%a"), "n": r["n"]})
        return out

    # ------------------------------------------------------------------ events
    def event(self, kind, text, job_id=None):
        eid = self.x("INSERT INTO events(ts,kind,text,job_id) VALUES(?,?,?,?)", (time.time(), kind, text, job_id))
        if eid and eid % 200 == 0:
            self.x("DELETE FROM events WHERE id < ?", (eid - 2000,))
        return eid
