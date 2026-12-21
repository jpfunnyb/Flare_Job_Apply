"""iCIMS (beta): career-site search for discovery, best-effort applying.

iCIMS sites vary a lot between employers and usually want an account; when the form
can't be finished the job is marked so you can apply by hand."""
import re
from urllib.parse import quote_plus, urlparse

from ..forms import pause, run_flow, StepResult
from .base import Adapter, http, strip_html

BUTTONS = dict(submit=r"^\s*submit( application)?\s*$", next=r"^\s*(next|continue|save (and|&) continue)\s*$", review=r"(?!)")


class ICIMS(Adapter):
    ats = "icims"
    label = "iCIMS"

    def verify(self, token):
        try:
            return "icims" in str(http(f"https://{token}/jobs/search?ss=1&in_iframe=1")).lower()
        except Exception:
            return False

    def discover(self, company, search_titles, limit=25):
        host = company["token"]
        found = {}
        for q in (search_titles or [""])[:3]:
            try:
                html = http(f"https://{host}/jobs/search?ss=1&searchKeyword={quote_plus(q)}&in_iframe=1", timeout=40)
            except Exception as e:
                raise RuntimeError(f"iCIMS site not reachable: {e}")
            for m in re.finditer(r'href="(https?://[^"]+/jobs/(\d+)/[^"/]+/job)[^"]*"[^>]*>(.*?)</a>', str(html), re.S):
                url, jid, title = m.group(1), m.group(2), strip_html(m.group(3))
                if jid not in found and title and len(title) < 150:
                    found[jid] = (url, title)
            if len(found) >= limit:
                break
        jobs = []
        for jid, (url, title) in list(found.items())[:limit]:
            desc, loc = "", ""
            try:
                page = str(http(url + "?in_iframe=1", timeout=30))
                m = re.search(r'class="iCIMS_JobContent[^"]*"(.*?)<div class="iCIMS_(Footer|JobOptions)', page, re.S)
                desc = strip_html(m.group(1)) if m else strip_html(page)[:8000]
                lm = re.search(r"Job Locations?\s*</[^>]+>\s*<[^>]+>([^<]+)", page)
                loc = lm.group(1).strip() if lm else ""
            except Exception:
                pass
            jobs.append({"source": "icims", "ext_id": f"{host}:{jid}", "company": company["name"],
                         "company_id": company.get("id"), "title": title, "location": loc, "url": url,
                         "apply_url": url.rsplit("/job", 1)[0] + "/login", "description": desc})
        return jobs

    def apply(self, page, job, ctx):
        ctx.step(10, "Opening posting")
        if not self.goto(page, job["url"]):
            return StepResult("blocked", "human-verification page")
        frame = next((f for f in page.frames if "in_iframe=1" in (f.url or "")), None)
        tgt = frame or page
        try:
            btn = tgt.get_by_role("link", name=re.compile(r"apply (for this job|now|online)|^apply$", re.I))
            if btn.count():
                btn.first.click()
                pause(2.5, 3.5)
        except Exception:
            pass
        frame = next((f for f in page.frames if "in_iframe=1" in (f.url or "")), None)
        root_fn = (lambda: frame.locator("body")) if frame else (lambda: page.locator("body"))
        body = (frame.locator("body").inner_text() if frame else self.body(page)).lower()
        if re.search(r"create (an )?account|password", body) and "email" in body:
            host = urlparse(page.url).netloc
            email, password, _ = ctx.accounts(host)
            ctx.log(f"iCIMS asked for a sign-in on {host}")
        ctx.step(30, "Filling the form")
        res = run_flow(page, root_fn, ctx.answerer, job, ctx.resume_path, ctx.resume_name, BUTTONS,
                       practice=ctx.practice, before_submit=lambda r: ctx.shot(page), max_steps=12)
        if res.status == "submitted":
            if not self.confirmed(page):
                res.detail = "submitted (no confirmation message seen)"
            ctx.shot(page)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(page, f"icims_{job['id']}")
            if res.status == "stuck":
                res.detail += " (iCIMS support is beta: you may need to apply by hand)"
        return res
