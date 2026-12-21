"""LinkedIn Easy Apply (optional). Needs one sign-in in Flare's own browser window.

Only one bot works LinkedIn at a time, because the sign-in lives in one browser profile.
LinkedIn's terms don't allow automation; keep the daily cap low."""
import re
from urllib.parse import quote_plus

from ..forms import pause, run_flow, StepResult
from .base import Adapter

BUTTONS = dict(submit=r"^\s*submit application\s*$", review=r"^\s*review( your application)?\s*$",
               next=r"^\s*(continue to next step|next)\s*$")


class SignInNeeded(Exception):
    """LinkedIn wants the person to sign in. Only they can do that, so the bot waits for them."""


class LinkedIn(Adapter):
    BASE = "https://www.linkedin.com"
    ats = "linkedin"
    label = "LinkedIn"
    needs_signed_in_browser = True

    def logged_in(self, page):
        """Signed in = LinkedIn's session cookie is there and the page isn't asking for a password or a code."""
        if re.search(r"/login|/authwall|/uas/|/checkpoint|/signup", page.url):
            return False
        if not any(c["name"] == "li_at" for c in page.context.cookies(self.BASE)):
            return False
        return page.locator('input[type="password"]').count() == 0

    def search_urls(self, titles, locations, remote_ok):
        locs = locations or ["United States"]
        urls = []
        for t in titles[:6]:
            for l in locs[:3]:
                urls.append(f"{self.BASE}/jobs/search/?keywords={quote_plus(t)}&location={quote_plus(l)}&f_AL=true&f_TPR=r604800")
            if remote_ok:
                urls.append(f"{self.BASE}/jobs/search/?keywords={quote_plus(t)}&location=United%20States&f_AL=true&f_WT=2&f_TPR=r604800")
        return urls

    def scout(self, page, titles, locations, remote_ok, limit=60):
        """Find Easy Apply job ids from LinkedIn searches."""
        out = []
        for url in self.search_urls(titles, locations, remote_ok):
            if len(out) >= limit:
                break
            clear = self.goto(page, url)
            if not self.logged_in(page):
                raise SignInNeeded()
            if not clear:
                raise RuntimeError("LinkedIn showed a human-verification check")
            self._unblank(page)
            for _ in range(6):
                page.evaluate("""() => { document.scrollingElement.scrollBy(0, 1200);
                    for (const e of document.querySelectorAll('main *, [class*="list"]')) {
                      const st = getComputedStyle(e);
                      if (/(auto|scroll)/.test(st.overflowY) && e.scrollHeight > e.clientHeight + 50) e.scrollBy(0, 1200); } }""")
                pause(0.6, 1.1)
            ids = page.evaluate("""() => { const s = new Set();
                document.querySelectorAll('[data-job-id],[data-occludable-job-id],[data-entity-urn]').forEach(e => {
                  for (const a of ['data-job-id','data-occludable-job-id','data-entity-urn']) {
                    const m = (e.getAttribute(a)||'').match(/(\\d{6,})/); if (m) s.add(m[1]); } });
                document.querySelectorAll('a[href]').forEach(a => {
                  const m = a.href.match(/\\/jobs\\/view\\/(?:[^/?]*-)?(\\d{6,})|currentJobId=(\\d{6,})/); if (m) s.add(m[1]||m[2]); });
                return [...s]; }""")
            for i in ids:
                out.append({"source": "linkedin", "ext_id": i, "company": "", "title": "(LinkedIn job)",
                            "url": f"{self.BASE}/jobs/view/{i}/", "apply_url": f"{self.BASE}/jobs/view/{i}/"})
        return out

    def _text(self, page, selectors):
        for sel in selectors:
            loc = page.locator(sel).first
            try:
                if loc.count():
                    t = loc.inner_text(timeout=3000).strip()
                    if t:
                        return t
            except Exception:
                continue
        return ""

    def _unblank(self, page):
        """LinkedIn sometimes loads to an empty white page. Reload it once before giving up."""
        for _ in range(2):
            if len(self.body(page, 2000).strip()) > 200:
                return
            pause(2.0, 3.0)
            try:
                page.reload(wait_until="domcontentloaded", timeout=45000)
            except Exception:
                pass
            pause(2.0, 3.0)

    def prepare(self, page, job):
        """Open the posting and read title/company/description. Returns (fields, reason_to_skip)."""
        clear = self.goto(page, job["url"])
        if not self.logged_in(page):
            return {}, "SIGNIN"
        if not clear:
            return {}, "BLOCKED"
        self._unblank(page)
        title = self._text(page, [".job-details-jobs-unified-top-card__job-title h1", ".top-card-layout__title", "main h1", "h1"])
        parts = (page.title() or "").split(" | ")
        if (not title or len(title) > 150) and len(parts) >= 2:
            title = parts[0]
        company = self._text(page, [".job-details-jobs-unified-top-card__company-name", 'a[href*="/company/"]'])
        if not company and len(parts) >= 3:
            company = parts[1]
        location = self._text(page, [".job-details-jobs-unified-top-card__primary-description-container",
                                     ".job-details-jobs-unified-top-card__tertiary-description-container"]).split("·")[0].strip()
        desc = self._text(page, ["#job-details", ".jobs-description__content", ".jobs-box__html-content", "article"]) or self.body(page)
        body = self.body(page, 6000)
        fields = {"title": title.split("\n")[0][:200], "company": company.split("\n")[0][:120], "location": location[:120],
                  "description": desc[:15000]}
        if re.search(r"Applied \d+ (minute|hour|day|week|month)s? ago|Application submitted", body):
            return fields, "already applied"
        if re.search(r"No longer accepting applications", body, re.I):
            return fields, "no longer accepting applications"
        if not self._easy_apply(page):
            return fields, "no Easy Apply on this posting"
        return fields, None

    def _easy_apply(self, page):
        rx = re.compile(r"easy apply", re.I)
        for btns in (page.get_by_role("button", name=rx), page.get_by_role("link", name=rx)):
            for i in range(btns.count()):
                try:
                    if btns.nth(i).is_visible():
                        return btns.nth(i)
                except Exception:
                    continue
        return None

    def _root(self, page):
        sel = 'dialog[open], [data-testid="dialog"], .jobs-easy-apply-modal, [role="dialog"], [aria-modal="true"]'
        for frame in [page.main_frame] + [f for f in page.frames if f is not page.main_frame]:
            try:
                dlg = frame.locator(sel)
                for i in range(dlg.count() - 1, -1, -1):
                    d = dlg.nth(i)
                    if d.is_visible() and re.search(r"apply|resume|contact|question|review|submit|next",
                                                    (d.inner_text(timeout=2000) or "")[:3000], re.I):
                        return d
            except Exception:
                continue
        if "/apply" in page.url:
            main = page.locator("main")
            return main.first if main.count() else page.locator("body")
        return None

    def _unfollow(self, root):
        cb = root.locator('#follow-company-checkbox, input[id*="follow-company"]')
        try:
            if cb.count() and cb.first.is_checked():
                lab = root.locator('label[for="follow-company-checkbox"]')
                (lab.first if lab.count() else cb.first).click(force=True)
        except Exception:
            pass

    def apply(self, page, job, ctx):
        if job["url"].rstrip("/") not in page.url:
            fields, why = self.prepare(page, job)
            if why:
                return StepResult("stuck", why)
        btn = self._easy_apply(page)
        if not btn:
            return StepResult("stuck", "Easy Apply button disappeared")
        ctx.step(20, "Opening Easy Apply")
        newp = None
        try:
            with page.context.expect_page(timeout=4000) as info:
                btn.click()
            newp = info.value
            newp.wait_for_load_state("domcontentloaded", timeout=20000)
        except Exception:
            pass
        ap = newp or page
        for _ in range(12):
            pause(0.8, 1.2)
            if self._root(ap) is not None:
                break
        if self._root(ap) is None:
            ctx.dump(ap, f"linkedin_noopen_{job['ext_id']}")
            if newp:
                newp.close()
            return StepResult("stuck", "Easy Apply window didn't open")
        ctx.step(35, "Filling the form")

        def before(root):
            self._unfollow(root)
            ctx.step(85, "Submitting")
            ctx.shot(ap)
        res = run_flow(ap, lambda: self._root(ap), ctx.answerer, job, ctx.resume_path, ctx.resume_name,
                       BUTTONS, practice=ctx.practice, before_submit=before)
        if res.status == "submitted":
            pause(2.5, 4.0)
            if not re.search(r"application was sent|application sent|applied", self.body(ap, 8000), re.I):
                res.detail = "submitted (no confirmation seen)"
            ctx.shot(ap)
        elif res.status in ("stuck", "unanswered"):
            ctx.dump(ap, f"linkedin_{res.status}_{job['ext_id']}")
        try:
            d = ap.get_by_role("button", name=re.compile(r"^dismiss$", re.I))
            if d.count():
                d.first.click()
                pause()
            disc = ap.get_by_role("button", name=re.compile(r"^discard$", re.I))
            if disc.count() and disc.first.is_visible():
                disc.first.click()
        except Exception:
            pass
        if newp:
            try:
                newp.close()
            except Exception:
                pass
        return res
