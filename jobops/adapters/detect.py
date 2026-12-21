"""Work out which system a careers link uses."""
import re
from urllib.parse import parse_qs, urlparse

from .greenhouse import Greenhouse
from .lever import Lever
from .workday import Workday, parse_url as wd_parse
from .icims import ICIMS
from .linkedin import LinkedIn
from .generic import Generic

ADAPTERS = {a.ats: a for a in (Greenhouse(), Lever(), Workday(), ICIMS(), LinkedIn(), Generic())}


def adapter(ats):
    return ADAPTERS.get(ats) or ADAPTERS["generic"]


def detect(url):
    """Returns dict(ats, token, job_id) for a careers or job link."""
    url = (url or "").strip()
    if not re.match(r"https?://", url):
        url = "https://" + url
    u = urlparse(url)
    host = u.netloc.lower()
    parts = [p for p in u.path.split("/") if p]
    qs = parse_qs(u.query)
    if "greenhouse.io" in host:
        if qs.get("for"):
            return {"ats": "greenhouse", "token": qs["for"][0], "job_id": (qs.get("token") or [None])[0]}
        if parts and parts[0] not in ("embed", "v1"):
            jid = parts[2] if len(parts) >= 3 and parts[1] == "jobs" else None
            return {"ats": "greenhouse", "token": parts[0], "job_id": jid}
    if host.endswith("lever.co") and parts:
        return {"ats": "lever", "token": parts[0], "job_id": parts[1] if len(parts) > 1 and parts[1] != "apply" else None}
    if "myworkdayjobs.com" in host:
        p = wd_parse(url)
        if p:
            jid = None
            if "job" in parts:
                jid = "/".join(parts[parts.index("job"):])
            return {"ats": "workday", "token": "/".join(p), "job_id": jid}
    if "icims.com" in host:
        m = re.search(r"/jobs/(\d+)", u.path)
        return {"ats": "icims", "token": host, "job_id": m.group(1) if m else None}
    if "linkedin.com" in host:
        m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d+)", u.path) or re.search(r"currentJobId=(\d+)", u.query)
        return {"ats": "linkedin", "token": "", "job_id": m.group(1) if m else None}
    if "gh_jid" in qs:
        return {"ats": "generic", "token": host, "job_id": qs["gh_jid"][0]}
    return {"ats": "generic", "token": host, "job_id": None}


def company_name_from_token(token):
    t = token.split("/")[0].split(".")[0]
    t = re.sub(r"^careers-", "", t)
    return " ".join(w.capitalize() for w in re.split(r"[-_]+", t) if w)
