"""Default settings and the candidate profile shape."""
import copy

DEFAULTS = {
    "setup_done": False,
    "consent": False,
    # bots
    "bots": 2,
    "show_browsers": True,           # visible windows are slower but get flagged less
    "practice_mode": True,           # fills every form but never presses Submit
    "daily_cap": 40,
    "delay_min": 45,
    "delay_max": 120,
    "stop_on_check": True,
    "review_resume": False,          # approve each tailored resume before it sends
    # matching
    "min_score": 55,
    "titles": [],                    # job titles to target (from the resume, editable)
    "locations": [],                 # e.g. ["Phoenix, AZ"]
    "remote_ok": True,
    "exclude_companies": [],
    "theme": "auto",                 # auto | light | dark
    "keep_watching": False,          # after a scan, keep running and check every hour
    "notify": True,                  # pop-ups when Flare needs you
    "tutorial_seen": False,          # stop offering the tutorial on Home
    "exclude_words": [],             # in job titles: "senior", "intern"...
    "salary_floor": 0,
    "salary_ceiling": 0,
    "desired_salary": 0,
    "watch_interval_min": 60,
    "max_jobs_per_company": 25,
    # resume
    "template": "ats",
    "tailor": True,
    # AI (optional; the user's own key, stored only on this computer)
    "ai_key": "",
    "ai_model": "claude-haiku-5-5",
    "ai_free_text": True,
    # LinkedIn (optional; needs one sign-in)
    "linkedin_enabled": False,
}

EMPTY_PROFILE = {
    "contact": {"first_name": "", "last_name": "", "email": "", "phone": "", "city": "", "state": "",
                "zip": "", "address": "", "country": "United States", "linkedin": "", "website": ""},
    "headline": "",
    "summary": "",
    "experience": [],       # [{id, title, company, location, start, end, bullets:[{id,text}]}]
    "education": [],        # [{id, degree, school, year}]
    "skills": [],
    "certifications": [],
    "titles": [],           # job titles found in the resume
    "industries": [],
    "total_years": 0,
    "highest_education": "",
    "work_authorized": "Yes",
    "need_sponsorship": "No",
    "relocate": "No",
    "notice": "2 weeks",
    "clearance": "",
    "local_area": [],       # extra city names you can commute to
    "eeo": {"gender": "decline", "race": "decline", "hispanic": "decline", "veteran": "decline", "disability": "decline"},
    "cover_note": "",
}

TEMPLATES = {
    "ats": "Plain ATS",
    "classic": "Classic",
    "modern": "Modern",
    "compact": "Compact",
}


def settings(db):
    s = copy.deepcopy(DEFAULTS)
    s.update(db.get("settings", {}) or {})
    return s


def save_settings(db, changes):
    s = db.get("settings", {}) or {}
    for k, v in changes.items():
        if k in DEFAULTS:
            s[k] = v
    db.set("settings", s)
    return settings(db)


def profile(db):
    p = copy.deepcopy(EMPTY_PROFILE)
    stored = db.get("profile", {}) or {}
    for k, v in stored.items():
        if k in ("contact", "eeo") and isinstance(v, dict):
            p[k].update(v)
        else:
            p[k] = v
    return p


def save_profile(db, prof):
    p = profile(db)
    for k, v in (prof or {}).items():
        if k in EMPTY_PROFILE:
            if k in ("contact", "eeo") and isinstance(v, dict):
                p[k].update(v)
            else:
                p[k] = v
    _ensure_ids(p)
    db.set("profile", p)
    return p


def _ensure_ids(p):
    """Every experience and bullet gets a stable id so the tailor can only pick existing ones."""
    for i, e in enumerate(p.get("experience", [])):
        e.setdefault("id", f"e{i + 1}")
        bl = []
        for j, b in enumerate(e.get("bullets", [])):
            if isinstance(b, str):
                b = {"text": b}
            b.setdefault("id", f"{e['id']}b{j + 1}")
            if b.get("text", "").strip():
                bl.append(b)
        e["bullets"] = bl
    for i, ed in enumerate(p.get("education", [])):
        ed.setdefault("id", f"d{i + 1}")
