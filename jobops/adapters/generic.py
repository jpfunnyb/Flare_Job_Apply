"""Any other careers page: open it, press Apply, and try the form."""
import re

from ..forms import pause, run_flow, StepResult
from .base import Adapter

BUTTONS = dict(submit=r"^\s*(submit|send)( (my|your))?( application)?\s*$",
               next=r"^\s*(next|continue|save (and|&) continue)\s*$", review=r"^\s*review\s*$")


class Generic(Adapter):
    ats = "generic"
    label = "Company site"

    def apply(self, page, job, ctx):
        ctx.step(10, "Opening posting")
        if not self.goto(page, job.get("apply_url") or job["url"]):
            return StepResult("blocked", "human-verification page")
        if not page.locator("input[type=file], textarea").count():
            for rx in (r"^\s*apply( now| for this (job|position|role)| online)?\s*$", r"apply"):
                for getter in (lambda: page.get_by_role("button", name=re.compile(rx, re.I)),
                               lambda: page.get_by_role("link", name=re.compile(rx, re.I))):
                    loc = getter()
                    if loc.count():
                        try:
                            loc.first.click()
                            pause(2.5, 3.5)
                            break
                        except Exception:
                            continue
                if page.locator("input[type=file], textarea, form input").count():
                    break
        # forms embedded from another site
        frame = next((f for f in page.frames if f is not page.main_frame and
                      re.search(r"greenhouse|lever|apply|job|career", f.url or "", re.I)), None)
        root_fn = (lambda: frame.locator("body")) if frame else (lambda: page.locator("form").first if page.locator("form").count() else page.locator("body"))
        if not (frame or page.locator("form input, form textarea").count()):
            ctx.dump(page, f"generic_noform_{job['id']}")
            return StepResult("stuck", "couldn't find an application form on this page")
        ctx.step(30, "Filling the form")
        res = run_flow(page, root_fn, ctx.answerer, job, ctx.resume_path, ctx.resume_name, BUTTONS,
                       practice=ctx.practice, before_submit=lambda r: ctx.shot(page), max_steps=10)
        if res.status == "submitted":
            if not self.confirmed(page):
                res.detail = "submitted (no confirmation message seen)"
            ctx.shot(page)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(page, f"generic_{job['id']}")
        return res
