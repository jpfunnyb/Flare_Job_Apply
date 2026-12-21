"""Greenhouse: public job-board API for discovery, one-page application form."""
import re

from ..forms import pause, run_flow, StepResult
from .base import Adapter, HTTPError, http, strip_html

BUTTONS = dict(submit=r"^\s*submit( application)?\s*$", next=r"^\s*(next|continue)\s*$", review=r"(?!)")


class Greenhouse(Adapter):
    ats = "greenhouse"
    label = "Greenhouse"
    API = "https://boards-api.greenhouse.io/v1/boards"
    EMBED = "https://boards.greenhouse.io/embed/job_app"

    def verify(self, token):
        try:
            r = http(f"{self.API}/{token}")
            return isinstance(r, dict) and bool(r.get("name"))
        except Exception:
            return False

    def board_name(self, token):
        try:
            return http(f"{self.API}/{token}").get("name")
        except Exception:
            return None

    def discover(self, company, search_titles, limit=25):
        token = company["token"]
        try:
            data = http(f"{self.API}/{token}/jobs?content=true", timeout=40)
        except HTTPError as e:
            raise RuntimeError(f"Greenhouse board '{token}' not found ({e.code})")
        jobs = []
        for j in data.get("jobs", []):
            desc = strip_html(j.get("content", ""))
            jobs.append({
                "source": "greenhouse", "ext_id": f"{token}:{j['id']}", "company": company["name"],
                "company_id": company.get("id"), "title": j.get("title", ""),
                "location": (j.get("location") or {}).get("name", ""),
                "url": j.get("absolute_url") or "",
                "apply_url": f"{self.EMBED}?for={token}&token={j['id']}",
                "description": desc,
            })
        return jobs

    def apply(self, page, job, ctx):
        ctx.step(10, "Opening application")
        if not self.goto(page, job["apply_url"]):
            return StepResult("blocked", "human-verification page")
        # some boards put the form inside an iframe
        frame = None
        for f in page.frames:
            if "greenhouse" in (f.url or "") and f is not page.main_frame and "job_app" in f.url:
                frame = f
        root_fn = (lambda: frame.locator("body")) if frame else (lambda: page.locator("form#application-form, form#application_form, form").first
                                                                     if page.locator("form").count() else page.locator("body"))
        if "no longer" in self.body(page).lower() and "open" in self.body(page).lower():
            return StepResult("stuck", "posting closed")
        ctx.step(30, "Filling the form")
        res = run_flow(page, root_fn, ctx.answerer, job, ctx.resume_path, ctx.resume_name, BUTTONS,
                       practice=ctx.practice, before_submit=lambda r: (ctx.step(85, "Submitting"), ctx.shot(page)))
        if res.status == "submitted":
            pause(2, 3)
            b = self.body(page)
            if re.search(r"security code|verification code|enter the code", b, re.I):
                return StepResult("stuck", "Greenhouse emailed you a security code. Open the job, enter the code and submit by hand.")
            if not self.confirmed(page):
                res.detail = "submitted (no confirmation message seen)"
            ctx.shot(page)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(page, f"greenhouse_{job['ext_id']}")
        return res
