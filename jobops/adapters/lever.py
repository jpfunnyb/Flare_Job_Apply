"""Lever: public postings API for discovery, one-page application form."""
from ..forms import pause, run_flow, StepResult
from .base import Adapter, HTTPError, http

BUTTONS = dict(submit=r"^\s*submit( your)?( application)?\s*$", next=r"(?!)", review=r"(?!)")


class Lever(Adapter):
    ats = "lever"
    label = "Lever"
    API = "https://api.lever.co/v0/postings"

    def verify(self, token):
        try:
            r = http(f"{self.API}/{token}?mode=json&limit=1")
            return isinstance(r, list)
        except Exception:
            return False

    def discover(self, company, search_titles, limit=25):
        token = company["token"]
        try:
            data = http(f"{self.API}/{token}?mode=json", timeout=40)
        except HTTPError as e:
            raise RuntimeError(f"Lever board '{token}' not found ({e.code})")
        jobs = []
        for j in data if isinstance(data, list) else []:
            parts = [j.get("descriptionPlain") or ""]
            for lst in j.get("lists") or []:
                items = lst.get("content") or ""
                from .base import strip_html
                parts.append(f"{lst.get('text', '')}\n{strip_html(items)}")
            parts.append(j.get("additionalPlain") or "")
            sr = j.get("salaryRange") or {}
            if sr.get("min") and sr.get("max"):
                parts.append(f"Pay: ${sr['min']:,} - ${sr['max']:,} {sr.get('interval', '')}")
            cat = j.get("categories") or {}
            jobs.append({
                "source": "lever", "ext_id": f"{token}:{j['id']}", "company": company["name"],
                "company_id": company.get("id"), "title": j.get("text", ""),
                "location": cat.get("location") or ", ".join(cat.get("allLocations") or []),
                "url": j.get("hostedUrl") or "", "apply_url": j.get("applyUrl") or (j.get("hostedUrl", "") + "/apply"),
                "description": "\n\n".join(p for p in parts if p).strip(),
            })
        return jobs

    def apply(self, page, job, ctx):
        ctx.step(10, "Opening application")
        if not self.goto(page, job["apply_url"]):
            return StepResult("blocked", "human-verification page")
        if page.locator("form").count() == 0:
            return StepResult("stuck", "posting closed or no application form")
        ctx.step(30, "Filling the form")
        res = run_flow(page, lambda: page.locator("form").first, ctx.answerer, job, ctx.resume_path, ctx.resume_name,
                       BUTTONS, practice=ctx.practice, before_submit=lambda r: (ctx.step(85, "Submitting"), ctx.shot(page)))
        if res.status == "submitted":
            if not self.confirmed(page, r"application submitted|thanks? (you )?for applying|we('ve| have) received"):
                res.detail = "submitted (no confirmation message seen)"
            ctx.shot(page)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(page, f"lever_{job['ext_id']}")
        return res
