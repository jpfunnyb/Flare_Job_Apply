"""Answers application questions from the profile, your saved answers, and (optionally)
Claude grounded in your resume.

answer() returns the text to type, the option to pick, "Yes"/"No" for checkboxes,
or None when it can't answer truthfully. Unanswered required questions go to the
Question inbox; you answer once and every later form reuses it.
"""
import re
import time

from .resume.parse import profile_text

US_STATES = {"AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
             "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
             "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky", "LA": "louisiana",
             "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
             "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
             "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina",
             "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
             "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas",
             "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
             "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia"}


ASK = object()   # "the resume can't say; ask the person"


def qkey(text):
    """Normalized question text used to remember answers."""
    t = norm(text).lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:200]


def _toks(k):
    return set(w for w in k.split() if len(w) > 2)
DECLINE = r"decline|not (wish|want)|prefer not|choose not|don'?t wish|do not wish|rather not|not to (answer|disclose|say|self)"
PLACEHOLDER = r"^(select|choose|please select|--|—|select an option|pick)"


def norm(s):
    s = (s or "").replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    # labels often contain the text twice (screen-reader copy + visible copy)
    h = len(s) // 2
    if h > 3 and s[:h].strip() == s[h:].strip():
        s = s[:h].strip()
    s = re.sub(r"\s*(\*|\(required\)|required)\s*$", "", s, flags=re.I)
    return s.strip()


def _num_in_range(text, value):
    """True if `value` falls inside a range option like '3-5 years', '5+', 'Less than 1', '$90k - $110k'."""
    t = text.lower().replace(",", "")
    t = re.sub(r"\$?(\d+(?:\.\d+)?)\s*k\b", lambda m: str(int(float(m.group(1)) * 1000)), t)
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)]
    if not nums:
        return ("none" in t or "no experience" in t) and value == 0
    if re.search(r"less than|under|below|<", t):
        return value < nums[0]
    if re.search(r"\+|or more|more than|over|above|at least|>", t):
        return value >= nums[0]
    if len(nums) >= 2:
        return nums[0] <= value <= nums[1]
    return value == nums[0]


def safe_int(v, default=0):
    """First whole number in a config value ('5', 5, '0-5' -> 0, '$95,000' -> 95000)."""
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"\d[\d,]*", str(v or ""))
    return int(m.group(0).replace(",", "")) if m else default


def is_yn_question(q):
    return bool(re.match(r"(are|do|did|have|has|can|could|will|would|is|does|were|was)\b", q))


def choose_option(answer, options):
    """Find the option that matches `answer`."""
    if answer is None or not options:
        return None
    a = answer.strip().lower()
    opts = [(o, o.strip().lower()) for o in options]
    for o, ol in opts:
        if ol == a:
            return o
    for o, ol in opts:
        if ol.startswith(a + " ") or ol.startswith(a + ",") or ol.startswith(a + "."):
            return o
    if a in ("yes", "no"):
        return None
    for o, ol in opts:
        if a in ol:
            return o
    return None


class Answerer:
    """Built per job run from: profile (resume facts), settings, and the answer memory."""

    def __init__(self, profile, settings, memory, ai=None):
        c = profile.get("contact", {})
        st = (c.get("state") or "").strip()
        area = [x.lower() for x in (profile.get("local_area") or []) if x]
        if c.get("city"):
            area.append(c["city"].lower())
        if st:
            area += [", " + st.lower(), US_STATES.get(st.upper(), st).lower()]
        last = (profile.get("experience") or [{}])[0]
        yes_no = [
            (r"authori[sz]ed to work|legally (authorized|eligible|able) to work|eligible to work", profile.get("work_authorized") or "Yes"),
            (r"sponsor", profile.get("need_sponsorship") or "No"),
            (r"18 years|age of 18|at least 18", "Yes"),
            (r"background check|drug (test|screen)", "Yes"),
            (r"previously (worked|been employed)|former employee|worked (here|for us|for this company) before", "No"),
            (r"non-?compete|non-?solicit", "No"),
            (r"relative|family member.*(work|employ)", "No"),
            (r"convicted|felony", None),
        ]
        self.p = {
            "first_name": c.get("first_name"), "last_name": c.get("last_name"), "email": c.get("email"),
            "phone": c.get("phone"), "zip": c.get("zip"), "address": c.get("address"),
            "city": ", ".join(x for x in (c.get("city"), st) if x),
            "state_name": US_STATES.get(st.upper(), st).title() if st else None,
            "linkedin": c.get("linkedin") or c.get("website"), "website": c.get("website") or c.get("linkedin"),
            "current_title": last.get("title") if last.get("end", "").lower() in ("present", "current", "now", "") else None,
            "current_employer": last.get("company") if last.get("end", "").lower() in ("present", "current", "now", "") else None,
            "certifications_held": profile.get("certifications", []),
            "total_years_experience": profile.get("total_years", 0),
            "highest_education": profile.get("highest_education"),
            "education_option_order": _edu_order(profile.get("highest_education")),
            "relocate": profile.get("relocate") or "No",
            "notice_period": profile.get("notice") or "",
            "clearance_level": profile.get("clearance") or "",
            "polygraph": profile.get("polygraph") or "",
            "local_area": area,
            "eeo": profile.get("eeo", {}),
            "cover_note": profile.get("cover_note") or "",
            "desired_salary": settings.get("desired_salary") or 0,
            "skill_years": {},
            "yes_no": [(pat, v) for pat, v in yes_no if v],
        }
        self.cfg = {"apply": {"salary_floor": settings.get("salary_floor", 0),
                              "salary_ceiling": settings.get("salary_ceiling", 0)},
                    "ai": {"answer_free_text": settings.get("ai_free_text", True)}}
        self.profile = profile
        self.memory = memory or {}      # qkey -> value
        self.mem_toks = [(k, _toks(k), v) for k, v in self.memory.items()]
        self.ai = ai
        self.rules = [(re.compile(pat, re.I), val) for pat, val in self.p.get("yes_no", [])]
        self.skills = [(re.compile(pat, re.I), yrs) for pat, yrs in self.p.get("skill_years", {}).items()]
        self.used_ai = []

    def remembered(self, question):
        k = qkey(question)
        if not k:
            return None
        if k in self.memory:
            return self.memory[k]
        tk = _toks(k)
        nums = set(re.findall(r"\d+", k))
        best, score = None, 0.0
        for mk, mt, v in self.mem_toks:
            if not tk or not mt:
                continue
            if set(re.findall(r"\d+", mk)) != nums:
                continue    # "travel 25%" is not "travel 40%"; "$85k-120k" is not "$90k-115k"
            j = len(tk & mt) / len(tk | mt)
            if j > score:
                best, score = v, j
        return best if score >= 0.82 else None

    # ------------------------------------------------------------------
    def answer(self, question, kind, options=None, job=None):
        q = norm(question).lower()
        options = [o for o in (options or []) if o and not re.match(PLACEHOLDER, o.strip().lower())]
        job = job or {}
        if not q:
            return None
        mem = self.remembered(question)
        if mem not in (None, ""):
            if options and kind in ("select", "radio", "popup"):
                hit = choose_option(str(mem), options)
                if hit:
                    return hit
            elif kind == "checkbox":
                return "Yes" if str(mem).lower() in ("yes", "true", "1", "checked") else "No"
            else:
                return str(mem)
        for handler in (self._contact, self._eeo, self._marketing, self._clearance_level, self._polygraph,
                        self._years, self._range_ok, self._degree_yn, self._salary, self._start, self._education, self._hear,
                        self._language, self._location_fit, self._consent, self._yes_no, self._free_text):
            hit, val = handler(q, kind, options, job)
            if hit:
                if val is None:
                    return None
                if options and kind in ("select", "radio", "popup"):
                    return choose_option(val, options)
                return val
        return None

    def salary_for(self, job):
        """Number to give for salary questions on this job.
        If the posting lists a range: its midpoint, kept within your floor/ceiling
        (but never below the posting's own minimum). Otherwise your desired_salary."""
        a = self.cfg.get("apply", {})
        floor = safe_int(a.get("salary_floor", 0))
        ceiling = safe_int(a.get("salary_ceiling", 0)) or 10**9
        pay = job.get("pay") or ((job["pay_lo"], job["pay_hi"]) if job.get("pay_lo") and job.get("pay_hi") else None)
        if pay:
            lo, hi = pay
            target = (lo + hi) / 2
            target = max(floor, min(target, max(ceiling, lo)))
            return int(round(target / 1000.0) * 1000)
        return safe_int(self.p.get("desired_salary", 0))

    def _skill_years(self, q):
        """Years of experience with the thing a question names, worked out from the resume:
        the total length of roles whose title, employer or bullets mention it."""
        for rx, yrs in self.skills:
            if rx.search(q):
                return safe_int(yrs)
        m = (re.search(r"experience\s+(?:do you have\s+|that you have\s+|have you had\s+)?(?:with|in|using|working with|doing|as an?|on)\s+(.+?)\s*(?:\?|$)", q)
             or re.search(r"years of ((?:[\w+#./&-]+ ){1,4})experience", q)
             or re.search(r"years\s+(?:with|in|using|doing|as an?)\s+(.+?)\s*(?:\?|$)", q))
        if not m:
            return None
        filler = {"the", "a", "an", "and", "or", "of", "professional", "relevant", "related", "work", "experience", "years",
                  "industry", "field", "role", "do", "you", "have", "has", "had", "with", "in", "using", "working", "as",
                  "your", "total", "how", "many", "much", "any", "hands-on", "direct", "previous", "prior"}
        topic = [re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 5 else w
                 for w in re.findall(r"[a-z0-9+#./&-]+", m.group(1).lower()) if w not in filler]
        if not topic:
            return None
        total, mentioned = 0.0, False
        for e in self.profile.get("experience", []):
            text = " ".join([e.get("title", ""), e.get("company", "")] + [b.get("text", "") if isinstance(b, dict) else b for b in e.get("bullets", [])]).lower()
            if all(re.search(r"(?<![a-z0-9])" + re.escape(w), text) for w in topic):
                total += _role_years(e)
                mentioned = True
        if mentioned:
            cap = safe_int(self.p.get("total_years_experience", 0))
            return int(min(total, cap)) if cap else int(total)
        skills = " ".join(self.profile.get("skills", []) + self.profile.get("certifications", [])).lower()
        if all(w in skills for w in topic):
            return ASK         # listed as a skill but no dates: ask the person once
        return 0

    # ------------------------------------------------------------------ handlers
    def _contact(self, q, kind, options, job):
        p = self.p
        if kind == "popup":
            kind = "select"
        if kind not in ("text", "number", "select"):
            return False, None
        if "country code" in q and options:
            for o in options:
                if re.search(r"united states|\(\+1\)|\+1\b|^us\b", o, re.I):
                    return True, o
        table = [
            (r"\bfirst name|given name", p.get("first_name")),
            (r"\blast name|surname|family name", p.get("last_name")),
            (r"^(full |legal )?name$|^your name|full name|legal name", f"{p.get('first_name')} {p.get('last_name')}"),
            (r"e-?mail", p.get("email")),
            (r"phone|mobile|cell", p.get("phone")),
            (r"zip|postal", p.get("zip") or None),
            (r"^state$|^state/province|^province|state of residence", p.get("state_name")),
            (r"^country$|country of residence", "United States"),
            (r"street|address line|^address", p.get("address") or None),
            (r"^city|city,? state|\bcity\b|current location|where are you (located|based)|^location", p.get("city")),
            (r"linkedin", p.get("linkedin")),
            (r"website|portfolio|personal (site|url)", p.get("linkedin")),
            (r"(current|most recent) (job )?title|^job title|^title$|position title", p.get("current_title")),
            (r"(current|most recent) (company|employer)|^company( name)?$|^employer", p.get("current_employer")),
        ]
        for pat, val in table:
            if kind == "select":
                if val and re.search(pat, q):
                    for o in options:
                        if str(val).lower() in o.lower() or o.lower() in str(val).lower():
                            return True, o
                continue
            if re.search(pat, q):
                return True, (str(val) if val else None)
        return False, None

    def _eeo(self, q, kind, options, job):
        if not options:
            return False, None
        eeo = self.p.get("eeo", {})
        opts_l = " | ".join(options).lower()
        cat = None
        if re.search(r"gender|\bsex\b", q):
            cat = "gender"
        elif re.search(r"hispanic|latin", q):
            cat = "hispanic"
        elif re.search(r"\brace\b|ethnic", q):
            cat = "race"
        elif re.search(r"disab", q):
            cat = "disability"
        elif "veteran" in q and re.search(r"protected|identify|not a veteran|decline|wish|classification", opts_l):
            cat = "veteran"
        if not cat:
            return False, None
        want = (eeo.get(cat) or "decline").lower()
        if want == "decline":
            for o in options:
                if re.search(DECLINE, o, re.I):
                    return True, o
            return True, None
        if cat == "veteran" and re.search(r"\bnot\b|^no$", want):
            for o in options:
                if re.search(r"\bnot\b.*veteran|^no\b", o.lower()):
                    return True, o
            return True, None
        if cat == "veteran" and "protected" in want:
            for o in options:
                ol = o.lower()
                if "not" not in ol and re.search(r"identify as (one or more|a protected|protected)|i am a (protected )?veteran|protected veteran|^yes", ol):
                    return True, o
            return True, None
        if want in ("yes", "no"):
            for o in options:
                ol = o.lower()
                if re.match(want + r"\b", ol) or (want == "no" and re.search(r"\bnot\b|\bdo not\b|don'?t", ol) and not re.search(DECLINE, ol)) \
                        or (want == "yes" and not re.search(r"\bnot?\b|don'?t|" + DECLINE, ol)):
                    return True, o
            return True, None
        for o in options:   # whole words, so "male" never picks "Female"
            if re.search(r"(?<![a-z])" + re.escape(want) + r"(?![a-z])", o.lower()):
                return True, o
        return True, None

    def _marketing(self, q, kind, options, job):
        if kind == "checkbox" and re.search(r"\bfollow\b|sms|text message|marketing|newsletter|promotion|job alert|talent (community|network)", q):
            return True, "No"
        return False, None

    def _clearance_level(self, q, kind, options, job):
        if "clearance" not in q and "security level" not in q:
            return False, None
        level = self.p.get("clearance_level") or ""
        if kind in ("text", "textarea"):
            if is_yn_question(q):
                return False, None
            return True, level or "None"
        if not level and options and not all(o.strip().lower() in ("yes", "no") for o in options):
            for o in options:
                if re.search(r"^none|no clearance|not cleared|not applicable|^n/?a$", o.strip().lower()):
                    return True, o
            return True, None
        if options and not all(o.strip().lower() in ("yes", "no") for o in options):
            poly = (self.p.get("polygraph") or "").lower()
            best, best_score = None, -1
            for o in options:
                ol = o.lower()
                if "poly" in ol and (not poly or poly.split()[0] not in ol):
                    continue
                if re.search(r"none|no clearance|not cleared|interim", ol):
                    continue
                s = 0
                if "sci" in ol and ("ts" in ol or "top secret" in ol):
                    s = 3
                elif "top secret" in ol or re.search(r"\bts\b", ol):
                    s = 2
                elif "secret" in ol:
                    s = 1
                if s > best_score and s > 0:
                    best, best_score = o, s
            return True, best
        return False, None

    def _polygraph(self, q, kind, options, job):
        if not re.search(r"polygraph|\bpoly\b", q) or not options or all(o.lower() in ("yes", "no") for o in options):
            return False, None
        poly = self.p.get("polygraph")
        if not poly:
            return True, None
        for o in options:
            if poly.lower() in o.lower():
                return True, o
        return True, None

    def _years(self, q, kind, options, job):
        if not re.search(r"how many years|years of (\w+ ){0,3}experience|years'? (of )?experience|number of years|\byrs\b|experience.*\byears\b", q) \
                and not (kind == "number" and "year" in q):
            return False, None
        if re.search(r"what year|graduat|\bage\b|born|18 years", q):
            return False, None
        val = self._skill_years(q)
        if val is ASK:
            return True, None
        yes_no = kind == "checkbox" or (options and all(o.strip().lower() in ("yes", "no") for o in options))
        if yes_no:
            m = re.search(r"(\d+)\s*\+?\s*(or more\s+)?(years|yrs)", q)
            if not m:
                return False, None
            if val is None:
                return True, None   # unknown skill: don't guess
            return True, ("Yes" if val >= int(m.group(1)) else "No")
        if val is None:
            generic_words = r"(work|professional|relevant|total|overall|full[- ]time|related|paid)"
            specific = re.search(r"experience\s+(do you have\s+)?(with|in|using|working with|on|doing|as an?|of)\s+\S", q)
            m = re.search(r"years of ((?:[\w+#./&-]+ ){1,4})experience", q)
            if m and not re.fullmatch(generic_words + r"( " + generic_words + r")*", m.group(1).strip()):
                specific = True
            generic = re.search(generic_words + r"\s+(years|experience)", q) and not specific
            val = 0 if specific and not generic else safe_int(self.p.get("total_years_experience", 0))
        if options:
            for o in options:
                if _num_in_range(o, val):
                    return True, o
            return True, None
        return True, str(val)

    def _range_ok(self, q, kind, options, job):
        """'The pay range is $85,000 - 120,000. Does this range work for you?' -> compare with the pay floor."""
        if not re.search(r"(range|salary|pay|compensation).{0,80}(work for you|acceptable|comfortable|okay|ok with|agree)", q):
            return False, None
        if options and not any(o.strip().lower() in ("yes", "no") for o in options):
            return False, None
        nums = []
        for m in re.finditer(r"\$?\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k)?", q):
            v = float(m.group(1).replace(",", ""))
            if m.group(2):
                v *= 1000
            if v >= 1000:
                nums.append(v)
        floor = safe_int(self.cfg["apply"].get("salary_floor", 0))
        if not nums or not floor:
            return True, None          # no floor set: ask once, then it's remembered
        top = max(nums)
        if top < 1000 * 5:             # hourly numbers like $35 - $45
            top *= 2080
        return True, ("Yes" if top >= floor else "No")

    def _degree_yn(self, q, kind, options, job):
        """'Do you have a bachelor's degree in X, Y or a related field?' -> from the resume's education."""
        if not re.search(r"\b(bachelor|master|associate|doctora|ph\.?d|degree)", q):
            return False, None
        if not (options and all(o.strip().lower() in ("yes", "no") for o in options)) and kind != "checkbox":
            return False, None
        levels = ["associate", "bachelor", "master", "doctor"]
        have = (self.p.get("highest_education") or "").lower()
        degs = " ".join(str(e.get("degree", "")) for e in (self.profile.get("education") or [])).lower()
        hl = max([i for i, l in enumerate(levels) if l in have or l in degs] or [-1])
        if re.search(r"\bb\.?s\.?\b|\bb\.?a\.?\b", degs):
            hl = max(hl, 1)
        if re.search(r"\bm\.?s\.?\b|\bm\.?a\.?\b|mba", degs):
            hl = max(hl, 2)
        want = next((i for i, l in enumerate(levels) if l in q), 1 if "degree" in q else None)
        if hl < 0 or want is None:
            return True, None
        if hl < want:
            return True, "No"
        if re.search(r"\bdegree in\b|\bin (a |an )?(related|relevant|technical|stem)\b|field", q):
            words = set(re.findall(r"[a-z]{4,}", degs)) - {"bachelor", "master", "science", "arts", "degree", "university", "college", "cum", "laude", "associate", "doctor"}
            return True, ("Yes" if words and any(w in q for w in words) else None)
        return True, "Yes"

    def _salary(self, q, kind, options, job):
        if not re.search(r"salary|compensation|pay (expectation|requirement|range)|desired pay|expected pay|rate expectation|desired (wage|rate)|hourly rate", q):
            return False, None
        yearly = self.salary_for(job)
        if not yearly:
            return True, None
        val = round(yearly / 2080) if re.search(r"hour|/hr", q) else yearly
        if options:
            for o in options:
                if _num_in_range(o, val):
                    return True, o
            return True, None
        return True, str(val)

    def _start(self, q, kind, options, job):
        if not re.search(r"notice period|when can you start|earliest (start|available)|start date|available to start|availability to start", q):
            return False, None
        notice = self.p.get("notice_period") or ""
        if options:
            for o in options:
                if re.search(r"2 weeks|two weeks|14 days", o, re.I) and "2 week" in notice:
                    return True, o
            return True, None
        if kind == "text":
            return True, notice or None
        return False, None

    def _education(self, q, kind, options, job):
        if not re.search(r"highest (level of )?(education|degree)|education level|level of education", q):
            return False, None
        if options and all(o.strip().lower() in ("yes", "no") for o in options):
            return False, None
        if options:
            for want in self.p.get("education_option_order", []):
                for o in options:
                    if want.lower() in o.lower():
                        return True, o
            return True, None
        return True, self.p.get("highest_education")

    def _hear(self, q, kind, options, job):
        if not re.search(r"how did you (hear|find|learn)|where did you (hear|find|see|learn)|source of (this|application)|referral source", q):
            return False, None
        site = job.get("platform_name") or "Company website"
        if options:
            for want in (site, "job board", "online", "website", "other"):
                for o in options:
                    if want.lower() in o.lower():
                        return True, o
            return True, None
        return True, site

    def _language(self, q, kind, options, job):
        if not re.search(r"proficien|fluent|fluency|speak|language", q):
            return False, None
        if "english" not in q:
            return (True, "No") if not options or any(o.lower() == "no" for o in options) else (True, None)
        if options:
            for want in ("native", "bilingual", "fluent", "professional", "yes"):
                for o in options:
                    if want in o.lower():
                        return True, o
        return True, "Yes"

    def _location_fit(self, q, kind, options, job):
        if re.search(r"relocat", q):
            return True, self.p.get("relocate")
        if not re.search(r"commut|on-?site|onsite|in[- ]office|in person|hybrid|report to|work from (the|our) office", q):
            return False, None
        area = [a.lower() for a in (self.p.get("local_area") or []) if a]
        if not area:
            return True, None
        if any(a in q for a in area):
            local = True
        elif re.search(r"\b(to|in|at|from|near)\s+[a-z .'-]+,\s*[a-z]{2}\b", q):
            local = False   # names somewhere else
        else:
            local = any(a in (job.get("location") or "").lower() for a in area)
        if "remote" in (job.get("location") or "").lower() and not re.search(r"commut|on-?site|in[- ]office|report to", q):
            local = True
        return True, ("Yes" if local else "No")

    def _consent(self, q, kind, options, job):
        if kind == "checkbox" and re.search(r"agree|acknowledg|certif|consent|terms|privacy|confirm|attest|understand|accurate|true and complete", q):
            return True, "Yes"
        return False, None

    def _yes_no(self, q, kind, options, job):
        yn_field = kind == "checkbox" or (options and any(o.strip().lower() in ("yes", "no") for o in options)) \
            or (kind in ("text",) and q.endswith("?") and re.match(r"(are|do|did|have|has|can|will|would|is)\b", q))
        if not yn_field:
            return False, None
        held = [c.lower() for c in self.p.get("certifications_held", [])]
        if re.search(r"certif", q):
            # "Do you hold X?" -> Yes only for certs actually held
            for c in held:
                if c in q:
                    return True, "Yes"
        for rx, val in self.rules:
            if rx.search(q):
                return True, val
        if re.search(r"experience|familiar|worked with|knowledge of|proficient|hands-on|used\b", q):
            yrs = self._skill_years(q)
            if yrs is not None and yrs is not ASK:
                return True, ("Yes" if yrs > 0 else "No")
        return True, None

    def _free_text(self, q, kind, options, job):
        if kind not in ("text", "textarea"):
            return False, None
        note = (self.p.get("cover_note") or "").strip()
        if note and re.search(r"cover letter|message to (the )?hiring|note to|additional (information|comments)|why (are you|do you|would you)|interest(ed)? in (this|the) (role|position)|tell us about yourself|introduc|summary", q):
            return True, note
        if self.ai and self.ai.enabled and self.cfg.get("ai", {}).get("answer_free_text", True):
            try:
                out = self.ai.answer_text(profile_text(self.profile), q, job, max_chars=300 if kind == "text" else 900)
            except Exception:
                out = None
            if out:
                self.used_ai.append((q, out))
            return True, out
        return True, None


def _edu_order(level):
    order = {
        "Doctorate": ["doctor", "ph.d", "phd"],
        "Master's": ["master"],
        "Bachelor's": ["bachelor"],
        "Associate's": ["associate"],
        "Some college": ["some college", "no degree"],
        "High school": ["high school", "ged", "diploma"],
    }
    return order.get(level or "", [])


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _when(text, default_now=False):
    import datetime
    t = (text or "").lower()
    if not t.strip() or re.search(r"present|current|now|today", t):
        return datetime.date.today() if (default_now or re.search(r"present|current|now|today", t)) else None
    y = re.search(r"(19|20)\d{2}", t)
    if not y:
        return None
    mo = next((n for k, n in MONTHS.items() if k in t), 6)
    return datetime.date(int(y.group(0)), mo, 1)


def _role_years(e):
    a, b = _when(e.get("start")), _when(e.get("end"), default_now=True)
    if not a or not b or b < a:
        return 0.0
    return (b - a).days / 365.25
