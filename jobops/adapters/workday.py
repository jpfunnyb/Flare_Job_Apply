"""Workday: public search API for discovery; applying needs a free account per employer.

Flare creates that account with your email and a strong random password, stored only
on this computer (Settings > Accounts). Some employers email a verification link first;
the job then waits in Applications until you click it and press Retry."""
import re
from urllib.parse import urlparse

from ..forms import pause, run_flow, StepResult, visible_button
from .base import Adapter, HTTPError, http, strip_html

BUTTONS = dict(submit=r"^\s*submit\s*$", next=r"^\s*(save and continue|next|continue)\s*$", review=r"^\s*review\s*$")
AID = lambda a: f'[data-automation-id="{a}"]'


def parse_url(url):
    """https://acme.wd5.myworkdayjobs.com/en-US/External/job/... -> ('acme', 'wd5', 'External')"""
    u = urlparse(url)
    m = re.match(r"([\w-]+)\.(wd\d+)\.myworkdayjobs\.com$", u.netloc)
    if not m:
        return None
    parts = [p for p in u.path.split("/") if p]
    if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
        parts = parts[1:]
    if not parts:
        return None
    return m.group(1), m.group(2), parts[0]


class Workday(Adapter):
    ats = "workday"
    label = "Workday"
    HOST = "https://{tenant}.{wd}.myworkdayjobs.com"

    def base(self, token):
        tenant, wd, site = token.split("/")
        return self.HOST.format(tenant=tenant, wd=wd), tenant, site

    def verify(self, token):
        try:
            base, tenant, site = self.base(token)
            r = http(f"{base}/wday/cxs/{tenant}/{site}/jobs", data={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
            return isinstance(r, dict) and "jobPostings" in r
        except Exception:
            return False

    def discover(self, company, search_titles, limit=25):
        base, tenant, site = self.base(company["token"])
        found = {}
        for q in (search_titles or [""])[:4]:
            try:
                r = http(f"{base}/wday/cxs/{tenant}/{site}/jobs",
                         data={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}, timeout=40)
            except HTTPError as e:
                raise RuntimeError(f"Workday site not reachable ({e.code})")
            for p in r.get("jobPostings", []):
                path = p.get("externalPath")
                if path and path not in found:
                    found[path] = p
            if len(found) >= limit:
                break
        jobs = []
        for path, p in list(found.items())[:limit]:
            try:
                d = http(f"{base}/wday/cxs/{tenant}/{site}{path}", timeout=30).get("jobPostingInfo", {})
            except Exception:
                d = {}
            url = d.get("externalUrl") or f"{base}/{site}{path}"
            jobs.append({
                "source": "workday", "ext_id": f"{company['token']}:{d.get('jobReqId') or path}",
                "company": company["name"], "company_id": company.get("id"),
                "title": d.get("title") or p.get("title", ""), "location": d.get("location") or p.get("locationsText", ""),
                "url": url, "apply_url": url, "description": strip_html(d.get("jobDescription", "")),
            })
        return jobs

    # ------------------------------------------------------------------ apply
    def _click(self, page, aid=None, text=None, timeout=8000):
        loc = page.locator(AID(aid)) if aid else page.get_by_role("button", name=re.compile(text, re.I))
        try:
            loc.first.wait_for(state="visible", timeout=timeout)
            loc.first.click()
            return True
        except Exception:
            return False

    def _sign_in(self, page, ctx):
        host = urlparse(page.url).netloc
        email, password, is_new = ctx.accounts(host)
        body = self.body(page).lower()
        create_visible = page.locator(AID("createAccountSubmitButton")).count() > 0 or "create account" in body
        if is_new and create_visible:
            ctx.log(f"Creating a Workday account for {host}")
            for aid, val in (("email", email), ("password", password), ("verifyPassword", password)):
                f = page.locator(AID(aid))
                if f.count():
                    f.first.fill(val)
            cb = page.locator(AID("createAccountCheckbox"))
            if cb.count():
                try:
                    cb.first.check(force=True)
                except Exception:
                    pass
            if not self._click(page, "createAccountSubmitButton") and not self._click(page, text=r"^create account$"):
                return "couldn't find the Create Account button"
            pause(3, 4)
            b = self.body(page).lower()
            if re.search(r"already (exists|in use|registered)", b):
                self._click(page, "signInLink") or self._click(page, text=r"^sign in$")
                pause(1.5, 2.5)
            elif re.search(r"verify your (email|account)|verification (email|link)|check your email", b):
                return "VERIFY"
        if page.locator(AID("signInSubmitButton")).count() or page.locator(AID("password")).count():
            if page.locator(AID("signInLink")).count() and not page.locator(AID("signInSubmitButton")).count():
                self._click(page, "signInLink")
                pause(1, 2)
            for aid, val in (("email", email), ("password", password)):
                f = page.locator(AID(aid))
                if f.count():
                    f.first.fill(val)
            if not self._click(page, "signInSubmitButton") and not self._click(page, text=r"^sign in$"):
                return "couldn't find the Sign In button"
            pause(3, 4)
            b = self.body(page).lower()
            if re.search(r"verify your (email|account)|not been verified|verification", b):
                return "VERIFY"
            if re.search(r"wrong email|incorrect|invalid (email|password)|locked", b):
                return "Workday rejected the saved sign-in for this employer"
        return None

    def apply(self, page, job, ctx):
        ctx.step(8, "Opening posting")
        if not self.goto(page, job["apply_url"]):
            return StepResult("blocked", "human-verification page")
        if re.search(r"no longer (available|accepting)|job (is )?closed|page you are looking for", self.body(page), re.I) \
                and not page.locator(AID("adventureButton")).count():
            return StepResult("stuck", "posting closed")
        ctx.step(15, "Starting application")
        if not self._click(page, "adventureButton") and not self._click(page, text=r"^apply$"):
            ctx.dump(page, f"workday_noapply_{job['id']}")
            return StepResult("stuck", "no Apply button")
        pause(1.5, 2.5)
        self._click(page, "applyManually", timeout=6000) or self._click(page, text=r"apply manually", timeout=3000)
        pause(2, 3)
        ctx.step(22, "Signing in")
        why = self._sign_in(page, ctx)
        if why == "VERIFY":
            email = ctx.accounts(urlparse(page.url).netloc)[0]
            return StepResult("verify", f"Workday sent a verification email to {email}. Click the link in it, then press Retry on this job.")
        if why:
            ctx.dump(page, f"workday_signin_{job['id']}")
            return StepResult("stuck", why)
        ctx.step(30, "Filling the form")
        root_fn = lambda: page.locator(AID("applyFlowPage")).first if page.locator(AID("applyFlowPage")).count() else page.locator("body")
        steps = {"n": 0}

        def on_step(i):
            steps["n"] = i
            ctx.step(min(80, 30 + i * 9), f"Page {i + 1} of the application")
        res = run_flow(page, root_fn, ctx.answerer, job, ctx.resume_path, ctx.resume_name, BUTTONS,
                       practice=ctx.practice, before_submit=lambda r: (ctx.step(88, "Submitting"), ctx.shot(page)),
                       on_step=on_step, max_steps=12)
        if res.status == "submitted":
            if not self.confirmed(page, r"application (submitted|received)|thank you for (applying|your application)|successfully submitted|you('ve| have) applied"):
                res.detail = "submitted (no confirmation message seen)"
            ctx.shot(page)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(page, f"workday_{job['id']}_{res.status}")
        return res
