"""Optional Claude helper. Uses the person's own API key, called straight over HTTPS
(no extra packages). Every feature has an offline fallback when no key is set."""
import json
import re
import urllib.error
import urllib.request

API = "https://api.anthropic.com/v1/messages"


class AIError(Exception):
    pass


class AI:
    def __init__(self, key="", model="claude-haiku-5-5"):
        self.key = (key or "").strip()
        self.model = model or "claude-haiku-5-5"

    @property
    def enabled(self):
        return bool(self.key)

    # ------------------------------------------------------------------ transport
    def ask(self, system, prompt, max_tokens=1500, temperature=0.2):
        if not self.enabled:
            raise AIError("no API key")
        body = json.dumps({
            "model": self.model, "max_tokens": max_tokens, "temperature": temperature,
            "system": system, "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(API, data=body, method="POST", headers={
            "x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            raise AIError(f"Claude API error {e.code}: {msg}")
        except Exception as e:
            raise AIError(f"Claude API unreachable: {e}")
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    def ask_json(self, system, prompt, max_tokens=2500):
        txt = self.ask(system + "\nReply with JSON only, no prose, no code fences.", prompt, max_tokens)
        m = re.search(r"\{.*\}|\[.*\]", txt, re.S)
        if not m:
            raise AIError("AI reply had no JSON")
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise AIError(f"AI reply wasn't valid JSON: {e}")

    def test(self):
        out = self.ask("You are a test.", "Reply with the single word: ok", max_tokens=5)
        return "ok" in out.lower()

    # ------------------------------------------------------------------ features
    def parse_resume(self, text):
        system = ("You turn resume text into structured JSON. Copy facts exactly as written. "
                  "Never invent, embellish or infer anything that is not stated.")
        prompt = f"""Resume text:
<resume>
{text[:24000]}
</resume>

Return this JSON shape (empty string / empty list when the resume doesn't say):
{{"contact": {{"first_name":"","last_name":"","email":"","phone":"","city":"","state":"","zip":"","address":"","linkedin":"","website":""}},
 "headline": "current or target role in a few words",
 "summary": "the resume's own summary text, if any",
 "experience": [{{"title":"","company":"","location":"","start":"","end":"","bullets":["each bullet exactly as written"]}}],
 "education": [{{"degree":"","school":"","year":""}}],
 "skills": ["each skill"],
 "certifications": ["each certification or license"],
 "titles": ["3-6 job titles this person is qualified for, based only on their actual experience"],
 "industries": ["1-3 fields, e.g. Healthcare, Legal, Logistics"],
 "total_years": 0,
 "highest_education": "High school | Associate's | Bachelor's | Master's | Doctorate | Some college | "}}"""
        return self.ask_json(system, prompt, 4000)

    def score(self, profile_text, job):
        system = ("You are a blunt, realistic recruiter. Judge whether this candidate is a reasonable applicant "
                  "for this job based only on the resume. Licenses, degrees, clearances and years the job "
                  "REQUIRES are hard blockers if the resume doesn't show them.")
        prompt = f"""Candidate resume (structured):
{profile_text[:9000]}

Job: {job.get('title')} at {job.get('company')} ({job.get('location') or 'location not listed'})
<posting>
{(job.get('description') or '')[:9000]}
</posting>

JSON: {{"score": 0-100 fit, "chance": 0-100 realistic chance of an interview,
"blockers": ["hard requirements the candidate clearly lacks"], "reasons": ["3 short reasons, plain words"]}}"""
        return self.ask_json(system, prompt, 600)

    def suggest_employers(self, profile_text, titles, locations, remote_ok, n=25):
        system = ("You help a job seeker find real employers that hire for their roles. Only name real, "
                  "currently operating organizations. Prefer ones that post jobs on Greenhouse, Lever, "
                  "Workday or iCIMS. If you know an employer's careers page URL on one of those systems, give it; "
                  "otherwise leave url empty. Never invent URLs.")
        where = ", ".join(locations) or "anywhere in the United States"
        prompt = f"""Candidate:
{profile_text[:5000]}

Target titles: {', '.join(titles)}
Location: {where}{' (remote is fine)' if remote_ok else ''}

Return JSON: {{"titles": ["up to 6 job titles to search"], "employers": [{{"name": "", "url": "careers page URL or empty"}}]}}
Give about {n} employers."""
        return self.ask_json(system, prompt, 2500)

    def tailor(self, master, job):
        system = ("You tailor a resume to one job posting. STRICT RULES: use ONLY facts in the master resume. "
                  "You may reorder, choose and lightly reword bullets to use the posting's vocabulary, but never add "
                  "a tool, number, title, employer, duty, skill or certification that the master doesn't contain. "
                  "Every bullet you return must point to the id of the master bullet it came from.")
        prompt = f"""Master resume JSON:
{json.dumps(master)[:16000]}

Job: {job.get('title')} at {job.get('company')}
<posting>
{(job.get('description') or '')[:7000]}
</posting>

Return JSON:
{{"summary": "2-3 sentence summary using only master facts (or the master summary unchanged)",
 "experience": [{{"id": "master experience id", "bullets": [{{"id": "master bullet id", "text": "bullet, lightly reworded or unchanged"}}]}}],
 "skills": ["master skills, most relevant first"],
 "notes": ["short plain-language list of what you changed, e.g. 'Moved team-leadership bullet to top'"]}}
Keep every experience entry (in master order) but you may drop weak bullets (keep at least 2 per role)."""
        return self.ask_json(system, prompt, 3500)

    def answer_text(self, profile_text, question, job, max_chars=600):
        system = ("You write short, honest answers to job application questions in the candidate's voice, using only "
                  "facts from their resume. If the resume doesn't support an answer, reply exactly: UNKNOWN")
        prompt = f"""Resume:
{profile_text[:7000]}

Job: {job.get('title')} at {job.get('company')}
Posting excerpt: {(job.get('description') or '')[:2500]}

Question: {question}
Answer in under {max_chars} characters, plain text."""
        out = self.ask(system, prompt, max_tokens=400).strip()
        if not out or "UNKNOWN" in out:
            return None
        return out[:max_chars]
