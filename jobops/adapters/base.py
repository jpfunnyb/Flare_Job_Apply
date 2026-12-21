"""What every site adapter shares."""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..forms import pause

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
BLOCK_RX = re.compile(r"verify(ing)? you are (a )?human|are you a robot|unusual activity from your|"
                      r"complete the captcha|press (and|&) hold|confirm you('| a)re not a robot|just a moment\.\.\.", re.I)


class HTTPError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(f"HTTP {code} {msg}")
        self.code = code


def http(url, data=None, method=None, headers=None, timeout=25):
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8"}
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body else "GET"), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            ct = r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise HTTPError(e.code, e.reason)
    text = raw.decode("utf8", "replace")
    if "json" in ct or text[:1] in "[{":
        try:
            return json.loads(text)
        except Exception:
            pass
    return text


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "\n• ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def slugs(name):
    """Board-name guesses for an employer: 'Riverside Health, Inc.' -> riversidehealth, riverside-health..."""
    n = re.sub(r"[,.]?\s*\b(inc|llc|ltd|corp|corporation|co|company|group|holdings|plc|lp|llp)\b\.?", "", name, flags=re.I)
    n = re.sub(r"&", "and", n)
    w = re.findall(r"[a-z0-9]+", n.lower())
    if not w:
        return []
    out = ["".join(w), "-".join(w), w[0]]
    if len(w) > 1:
        out.append("".join(x[0] for x in w))
    return list(dict.fromkeys(x for x in out if len(x) > 1))


class ApplyContext:
    """Everything an adapter needs while applying."""

    def __init__(self, answerer, resume_path, practice, log, screenshot_path, debug_dir, accounts, profile, settings):
        self.answerer = answerer
        self.resume_path = str(resume_path)
        self.resume_name = Path(resume_path).name
        self.practice = practice
        self.log = log                    # log(text) -> timeline + live feed
        self.screenshot_path = screenshot_path
        self.debug_dir = Path(debug_dir)
        self.accounts = accounts          # callable(host) -> (email, password, is_new)
        self.profile = profile
        self.settings = settings
        self.step_cb = None               # step_cb(pct, text) -> dashboard progress

    def step(self, pct, text):
        if self.step_cb:
            self.step_cb(pct, text)

    def shot(self, page):
        try:
            page.screenshot(path=str(self.screenshot_path), full_page=False)
            return str(self.screenshot_path)
        except Exception:
            return None

    def dump(self, page, name):
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:70]
        try:
            (self.debug_dir / f"{safe}.html").write_text(page.content(), encoding="utf-8")
            page.screenshot(path=str(self.debug_dir / f"{safe}.png"))
        except Exception:
            pass


class Adapter:
    ats = "generic"
    label = "Company site"
    needs_signed_in_browser = False

    # discovery runs over plain HTTP (fast, no browser). Returns list of job dicts.
    def discover(self, company, search_titles, limit=25):
        return []

    def verify(self, token):
        """True if this board exists (used when guessing an employer's board)."""
        return False

    def apply(self, page, job, ctx):
        raise NotImplementedError

    # ---------------------------------------------------------------- helpers
    def goto(self, page, url):
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        pause(1.5, 2.5)
        for _ in range(8):
            if not self.blocked(page):
                return True
            time.sleep(3)
        return not self.blocked(page)

    def blocked(self, page):
        try:
            if page.locator('iframe[src*="challenges.cloudflare"], iframe[title*="challenge" i]').count():
                return True
            body = page.locator("body").inner_text(timeout=4000)
            return len(body) < 3000 and bool(BLOCK_RX.search(body))
        except Exception:
            return False

    def body(self, page, limit=10000):
        try:
            return page.locator("body").inner_text(timeout=5000)[:limit]
        except Exception:
            return ""

    def confirmed(self, page, rx=r"thank you for (applying|your application|your interest)|application (has been |was )?(received|submitted|sent)|we('ve| have) received your application|successfully (applied|submitted)"):
        for _ in range(6):
            if re.search(rx, self.body(page), re.I):
                return True
            pause(0.8, 1.2)
        return False
