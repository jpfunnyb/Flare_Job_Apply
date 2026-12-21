"""Does this job fit the person? Works for any field.

Without AI: compares job title/description to the titles, skills and experience on the
resume. With AI: Claude judges fit and interview chance, using the same hard blockers.
"""
import re

from .resume.tailor import words
from .resume.parse import profile_text

PAY_RX = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kK])?(?:\s*(?:/|per)\s*(yr|year|hr|hour|annually))?"
                    r"\.?\s*(?:-|–|—|to)\s*(?:USD\s*)?\$?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kK])?(?:\s*(?:/|per)\s*(yr|year|hr|hour|annually))?"
                    r"(?:\s*(an hour|hourly|per hour|/hour|a year|per year|annually))?", re.I)

LICENSE_RX = (r"\b(registered nurse|rn license|licensed (practical|vocational) nurse|lpn|lvn|nurse practitioner|"
              r"bar admission|admitted to (the|practice)|member of the .{0,20}bar|juris doctor|\bj\.?d\.?\b|"
              r"\bcpa\b|certified public accountant|professional engineer|\bp\.?e\.? license|"
              r"commercial driver'?s license|\bcdl\b|pharmacist license|pharmd|physician|\bmd\b|\bdo\b license|"
              r"licensed (clinical|professional|social|therapist|counselor)|lcsw|lpc|lmft|"
              r"real estate license|insurance license|series (6|7|63|65|66)|teaching (license|certificate|credential)|"
              r"dental hygien|radiolog(ic|y) tech|respiratory therapist|physical therapist|occupational therapist|"
              r"journeyman|master electrician|electrical license|plumbing license|cosmetology license)")
REQUIRED_NEAR = r"(required|must (have|hold|possess|be)|requires?|mandatory|active|current|valid|eligible for)"
CLEARANCE_REQ = (r"(active|current)?\s*(secret|top secret|ts/sci|ts//sci|ts)\s+(security\s+)?clearance[^.\n]{0,40}(required|is a must)|"
                 r"must (have|hold|possess|maintain) (an? )?(active |current )?(secret|top secret|ts/sci|ts//sci|dod|security) (security )?clearance|"
                 r"clearance required|requires? an? (active )?(secret|top secret|ts/sci) clearance")
DEGREE_REQ = r"(bachelor'?s|master'?s|4-year|four-year)\s+degree\s+(is\s+)?(required|in)|degree required|requires? (a|an) (bachelor|master)"
SENIOR = r"\b(senior|sr\.?|lead|principal|staff|director|head of|vp|vice president|chief|manager ii|iii)\b"
WORD_NUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
            "eight": "8", "nine": "9", "ten": "10", "twelve": "12", "fifteen": "15"}


def parse_pay(text):
    """Posted pay range as yearly dollars (low, high), or None."""
    for m in PAY_RX.finditer(text or ""):
        lo, lo_k, lo_u, hi, hi_k, hi_u, tail = m.groups()
        lo = float(lo.replace(",", "")) * (1000 if lo_k else 1)
        hi = float(hi.replace(",", "")) * (1000 if hi_k else 1)
        unit = " ".join(u for u in (lo_u, hi_u, tail) if u).lower()
        if re.search(r"hr|hour", unit) or (hi < 300 and not lo_k and not hi_k):
            lo, hi = lo * 2080, hi * 2080
        if 15000 <= lo <= hi <= 900000:
            return int(lo), int(hi)
    return None


def required_years(text):
    text = re.sub(r"\b(" + "|".join(WORD_NUM) + r")\b(\s*\(\d+\))?", lambda m: WORD_NUM[m.group(1)], text or "")
    yrs = [int(n) for n in re.findall(r"(\d{1,2})\s*\+?\s*(?:or more\s+)?years?(?:'| of)?(?:\s+\w+){0,6}?\s+experience", text)]
    yrs = [y for y in yrs if 0 < y < 30]
    return min(yrs) if yrs else None


def _license_blocker(desc, profile):
    held = " ".join(profile.get("certifications", []) + [profile.get("headline", "")] +
                    [e.get("title", "") for e in profile.get("experience", [])]).lower()
    for m in re.finditer(LICENSE_RX, desc, re.I):
        around = desc[max(0, m.start() - 120): m.end() + 120]
        if not re.search(REQUIRED_NEAR, around, re.I):
            continue
        name = m.group(0).lower()
        key = re.sub(r"\b(license|licensed|registered|active|current)\b", "", name).strip()
        if key and (key in held or name in held):
            continue
        if re.search(r"\brn\b|registered nurse", name) and re.search(r"\brn\b|registered nurse", held):
            continue
        return m.group(0)
    return None


def title_match(job_title, titles):
    jt = set(words(job_title))
    best = 0.0
    for t in titles:
        tw = set(words(t))
        if not tw or not jt:
            continue
        overlap = len(jt & tw) / len(tw)
        if t.lower() in job_title.lower():
            overlap = 1.0
        best = max(best, overlap)
    return best


def score_offline(job, profile, settings):
    title = job.get("title") or ""
    desc = job.get("description") or ""
    titles = (settings.get("titles") or []) + (profile.get("titles") or []) + [e.get("title", "") for e in profile.get("experience", [])[:3]]
    tm = title_match(title, [t for t in titles if t])
    score = 15 + 45 * tm
    reasons = [f"Title match {int(tm * 100)}%"]
    skills = profile.get("skills", [])
    dl = desc.lower()
    hits = [s for s in skills if len(s) > 1 and re.search(r"(?<![a-z0-9])" + re.escape(s.lower()) + r"(?![a-z0-9])", dl)]
    if skills:
        sk = min(30, 30 * len(hits) / max(4, min(len(skills), 10)))
        score += sk
        if hits:
            reasons.append("Skills in posting: " + ", ".join(hits[:4]))
    ry = required_years(desc)
    have = profile.get("total_years") or 0
    if ry is not None:
        if have >= ry:
            score += 10
            reasons.append(f"Asks {ry}+ yrs, you have {have}")
        elif have + 2 < ry:
            score -= 18
            reasons.append(f"Asks {ry}+ yrs, you have {have}")
        else:
            score -= 5
    if re.search(SENIOR, title, re.I) and have < 5:
        score -= 12
        reasons.append("Senior-level title")
    if re.search(DEGREE_REQ, desc, re.I) and profile.get("highest_education") not in ("Bachelor's", "Master's", "Doctorate"):
        score -= 12
        reasons.append("Degree required")
    return int(max(0, min(100, round(score)))), reasons


def blockers(job, profile, settings):
    """Hard reasons not to apply, regardless of score."""
    title = (job.get("title") or "").lower()
    company = (job.get("company") or "").lower()
    desc = job.get("description") or ""
    for w in settings.get("exclude_words", []):
        if w and re.search(r"\b" + re.escape(w.lower()) + r"\b", title):
            return f"title has “{w}”"
    for c in settings.get("exclude_companies", []):
        if c and c.lower() in company:
            return f"you excluded {c}"
    lic = _license_blocker(desc, profile)
    if lic:
        return f"requires a license you don't list ({lic})"
    if re.search(CLEARANCE_REQ, desc, re.I) and not profile.get("clearance"):
        return "requires a security clearance"
    pay = (job.get("pay_lo"), job.get("pay_hi"))
    floor = int(settings.get("salary_floor") or 0)
    if pay[1] and floor and pay[1] < floor:
        return f"pays up to ${pay[1]:,} (under your ${floor:,} minimum)"
    locs = [l.lower() for l in settings.get("locations", []) if l]
    jl = (job.get("location") or "").lower()
    if locs and jl and not (settings.get("remote_ok") and re.search(r"remote|anywhere|work from home", jl)):
        city_hits = [l.split(",")[0].strip() for l in locs]
        state_hits = [l.split(",")[1].strip() for l in locs if "," in l]
        if not any(c and c in jl for c in city_hits) and not any(s and re.search(r"\b" + re.escape(s) + r"\b", jl) for s in state_hits):
            if not re.search(r"remote", jl) or not settings.get("remote_ok"):
                return f"location {job.get('location')} isn't in your areas"
    return None


def evaluate(job, profile, settings, ai=None):
    """Returns dict(score, chance, reasons, blocker)."""
    if not job.get("pay_lo"):
        pay = parse_pay(job.get("description") or "")
        if pay:
            job["pay_lo"], job["pay_hi"] = pay
    b = blockers(job, profile, settings)
    score, reasons = score_offline(job, profile, settings)
    chance = None
    if not b and ai is not None and ai.enabled and score >= 25:
        try:
            r = ai.score(profile_text(profile), job)
            score = int(r.get("score", score))
            chance = int(r.get("chance")) if r.get("chance") is not None else None
            reasons = [x for x in (r.get("reasons") or []) if isinstance(x, str)][:4] or reasons
            bl = [x for x in (r.get("blockers") or []) if isinstance(x, str)]
            if bl:
                b = "AI: " + "; ".join(bl)[:160]
        except Exception as e:
            reasons.append(f"(AI scoring unavailable: {str(e)[:50]})")
    return {"score": score, "chance": chance, "reasons": reasons, "blocker": b}
